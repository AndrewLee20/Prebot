import { menuItems } from '../../src/data/menu.js';
import type { CartLine } from '../../src/types/cart.js';
import type { OrderPayload } from '../../src/services/orderService.js';
import { calculateSupplies } from '../../src/services/supplyRules.js';
import type { ServerResponse } from 'node:http';
import { runVercelHandler, type VercelNodeRequest } from '../../src/server/vercelNodeAdapter.js';
import { getDatabase } from '../../src/server/jetsonApi.js';

export const config = { api: { bodyParser: false } };

const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const supplyTypes = new Set(['cup', 'lid', 'straw', 'wet_tissue', 'fork']);

function json(body: unknown, status: number): Response {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value && typeof value === 'object') {
    return `{${Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, entry]) => `${JSON.stringify(key)}:${canonical(entry)}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

function receipt(row: Record<string, unknown>, orderUid: string) {
  return {
    orderUid,
    orderId: Number(row.order_id),
    status: row.status,
    receivedAt: row.received_at,
  };
}

function validatePayload(value: unknown): value is OrderPayload {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const payload = value as Partial<OrderPayload>;
  if (payload.schemaVersion !== 1 || typeof payload.orderUid !== 'string' || !uuidPattern.test(payload.orderUid)) return false;
  if (!Number.isSafeInteger(payload.orderId) || (payload.orderId ?? 0) < 1) return false;
  if (typeof payload.orderDate !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(payload.orderDate)
    || Number.isNaN(Date.parse(`${payload.orderDate}T00:00:00Z`))
    || new Date(`${payload.orderDate}T00:00:00Z`).toISOString().slice(0, 10) !== payload.orderDate) return false;
  if (typeof payload.orderTime !== 'string' || !/^([01]\d|2[0-3]):[0-5]\d:[0-5]\d$/.test(payload.orderTime)) return false;
  if (payload.orderType !== 'for_here' && payload.orderType !== 'takeout') return false;
  if (!Array.isArray(payload.items) || payload.items.length < 1 || !Array.isArray(payload.supplies)) return false;

  const lines: CartLine[] = [];
  for (const [index, entry] of payload.items.entries()) {
    if (!entry || typeof entry.menu !== 'string' || !Number.isSafeInteger(entry.quantity) || entry.quantity < 1) return false;
    if (entry.temperature !== 'HOT' && entry.temperature !== 'ICE') return false;
    const menu = menuItems.find((item) => item.nameEn === entry.menu);
    if (!menu || !menu.sizes.includes(entry.size) || !menu.temperatures.includes(entry.temperature)) return false;
    lines.push({ menuId: menu.id, item: menu, size: entry.size, temperature: entry.temperature, quantity: entry.quantity,
      dineType: payload.orderType === 'takeout' ? 'TO_GO' : 'FOR_HERE', key: `${menu.id}:${index}` });
  }

  for (const supply of payload.supplies) {
    if (!supply || !supplyTypes.has(supply.item) || !Number.isSafeInteger(supply.quantity) || supply.quantity < 1) return false;
    if ((supply.item === 'cup' || supply.item === 'lid') !== (typeof supply.size === 'string')) return false;
    if (supply.size !== undefined && !['S', 'BASIC', 'Tall', 'Venti'].includes(supply.size)) return false;
  }
  return canonical(calculateSupplies(lines)) === canonical(payload.supplies);
}

export async function POST(request: Request): Promise<Response> {
  if (!request.headers.get('content-type')?.toLowerCase().startsWith('application/json')) {
    return json({ error: { code: 'UNSUPPORTED_MEDIA_TYPE', message: 'Content-Type은 application/json이어야 합니다.' } }, 415);
  }
  let body: unknown;
  try {
    const raw = await request.text();
    if (new TextEncoder().encode(raw).byteLength > 64 * 1024) {
      return json({ error: { code: 'PAYLOAD_TOO_LARGE', message: '주문 데이터가 너무 큽니다.' } }, 413);
    }
    body = JSON.parse(raw) as unknown;
  }
  catch { return json({ error: { code: 'INVALID_JSON', message: '유효한 JSON 본문이 필요합니다.' } }, 400); }
  if (!validatePayload(body)) return json({ error: { code: 'INVALID_ORDER', message: '주문 필드 또는 메뉴 옵션이 올바르지 않습니다.' } }, 400);

  const idempotencyKey = request.headers.get('idempotency-key');
  if (idempotencyKey !== body.orderUid) {
    return json({ error: { code: 'IDEMPOTENCY_KEY_MISMATCH', message: 'Idempotency-Key는 orderUid와 같아야 합니다.' } }, 400);
  }

  if (!process.env.DATABASE_URL) return json({ error: { code: 'SERVER_MISCONFIGURED', message: 'DATABASE_URL 환경변수가 설정되지 않았습니다.' } }, 500);

  try {
    const sql = getDatabase();
    const [, inserted] = await sql.transaction([
      sql`SELECT version FROM prebot_queue_state WHERE id = TRUE FOR UPDATE`,
      sql`
        WITH numbered AS MATERIALIZED (
          SELECT nextval('prebot_order_number_seq') AS number
        ),
        queue_meta AS MATERIALIZED (
          SELECT COALESCE(MAX(queue_position), 0) AS tail,
            COALESCE(array_agg(order_uid ORDER BY queue_position, received_at, order_uid), '{}'::uuid[]) AS before_uids
          FROM prebot_orders WHERE status = 'queued'
        ),
        inserted AS (
          INSERT INTO prebot_orders (order_uid, order_id, order_date, order_time, order_type, payload, queue_position)
          SELECT ${body.orderUid}::uuid, numbered.number, ${body.orderDate}::date, ${body.orderTime}::time,
            ${body.orderType}, jsonb_set(${JSON.stringify(body)}::jsonb, '{orderId}', to_jsonb(numbered.number), true),
            queue_meta.tail + 1
          FROM numbered CROSS JOIN queue_meta
          ON CONFLICT (order_uid) DO NOTHING
          RETURNING order_uid, order_id, status, received_at, queue_position
        ),
        bumped AS (
          UPDATE prebot_queue_state state SET version = state.version + 1, updated_at = NOW(), updated_by = 'customer_order'
          WHERE state.id = TRUE AND EXISTS (SELECT 1 FROM inserted)
          RETURNING version
        ),
        audited AS (
          INSERT INTO prebot_queue_audit (queue_version, action, changed_by, before_order_uids, after_order_uids)
          SELECT bumped.version, 'order_added', 'customer_order', queue_meta.before_uids,
            queue_meta.before_uids || inserted.order_uid
          FROM inserted CROSS JOIN bumped CROSS JOIN queue_meta
          RETURNING audit_id
        )
        SELECT inserted.order_uid, inserted.order_id, inserted.status, inserted.received_at
        FROM inserted LEFT JOIN audited ON TRUE
      `,
    ]);
    if (inserted.length) return json(receipt(inserted[0], body.orderUid), 201);

    const existing = await sql`SELECT order_uid, order_id, status, received_at, payload FROM prebot_orders WHERE order_uid = ${body.orderUid}::uuid`;
    const storedPayload = existing[0]?.payload as OrderPayload | undefined;
    if (!existing.length || !storedPayload || canonical({ ...storedPayload, orderId: body.orderId }) !== canonical(body)) {
      return json({ error: { code: 'IDEMPOTENCY_CONFLICT', message: '같은 orderUid로 다른 주문 데이터가 이미 접수되었습니다.' } }, 409);
    }
    return json(receipt(existing[0], body.orderUid), 200);
  } catch (error) {
    console.error('[Prebot API] Order persistence failed', error);
    return json({ error: { code: 'ORDER_STORAGE_FAILED', message: '주문을 저장하지 못했습니다.' } }, 500);
  }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
