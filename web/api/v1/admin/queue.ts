import type { ServerResponse } from 'node:http';
import { getDatabase, json, requestError } from '../../../src/server/jetsonApi.js';
import { adminAuthReady, isAdminAuthenticated, unauthorized } from '../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export async function POST(request: Request): Promise<Response> {
  if (!adminAuthReady()) return json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, 503);
  if (!isAdminAuthenticated(request)) return unauthorized();

  let body: unknown;
  try {
    const raw = await request.text();
    if (new TextEncoder().encode(raw).byteLength > 32 * 1024) return json({ error: { code: 'PAYLOAD_TOO_LARGE' } }, 413);
    body = JSON.parse(raw) as unknown;
  } catch {
    return json({ error: { code: 'INVALID_JSON' } }, 400);
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return json({ error: { code: 'INVALID_REQUEST' } }, 400);
  const input = body as { action?: unknown; expectedVersion?: unknown; orderUids?: unknown };
  if (!Number.isSafeInteger(input.expectedVersion) || Number(input.expectedVersion) < 1
    || (input.action !== 'reorder' && input.action !== 'fifo_restore')) {
    return json({ error: { code: 'INVALID_REQUEST', message: 'action 또는 expectedVersion이 올바르지 않습니다.' } }, 400);
  }
  if (input.action === 'reorder' && (!Array.isArray(input.orderUids)
    || !input.orderUids.every((uid) => typeof uid === 'string' && uuidPattern.test(uid))
    || new Set(input.orderUids).size !== input.orderUids.length)) {
    return json({ error: { code: 'INVALID_REQUEST', message: 'orderUids는 중복 없는 UUID 배열이어야 합니다.' } }, 400);
  }

  try {
    const sql = getDatabase();
    const [, result] = await sql.transaction([
      sql`SELECT version FROM prebot_queue_state WHERE id = TRUE FOR UPDATE`,
      sql`
      WITH locked AS MATERIALIZED (
        SELECT version FROM prebot_queue_state WHERE id = TRUE
      ),
      current_queue AS MATERIALIZED (
        SELECT COALESCE(array_agg(order_uid ORDER BY queue_position, received_at, order_uid), '{}'::uuid[]) AS uids
        FROM prebot_orders WHERE status = 'queued'
      ),
      requested AS MATERIALIZED (
        SELECT value::uuid AS order_uid, ordinality AS position
        FROM jsonb_array_elements_text(${JSON.stringify(input.orderUids ?? [])}::jsonb) WITH ORDINALITY
      ),
      desired AS MATERIALIZED (
        SELECT order_uid, position FROM requested WHERE ${input.action} = 'reorder'
        UNION ALL
        SELECT order_uid, position FROM (
          SELECT order_uid, ROW_NUMBER() OVER (ORDER BY received_at, order_uid) AS position
          FROM prebot_orders WHERE status = 'queued'
        ) fifo WHERE ${input.action} = 'fifo_restore'
      ),
      validation AS MATERIALIZED (
        SELECT locked.version,
          locked.version = ${Number(input.expectedVersion)}::bigint AS version_matches,
          ${input.action} = 'fifo_restore' OR (
            cardinality(current_queue.uids) = (SELECT COUNT(*) FROM requested)
            AND NOT EXISTS (
              SELECT order_uid FROM unnest(current_queue.uids) AS current_uid(order_uid)
              EXCEPT SELECT order_uid FROM requested
            )
            AND NOT EXISTS (
              SELECT order_uid FROM requested
              EXCEPT SELECT order_uid FROM unnest(current_queue.uids) AS current_uid(order_uid)
            )
          ) AS order_matches
        FROM locked CROSS JOIN current_queue
      ),
      updated AS (
        UPDATE prebot_orders orders SET queue_position = desired.position
        FROM desired CROSS JOIN validation
        WHERE validation.version_matches AND validation.order_matches
          AND orders.order_uid = desired.order_uid AND orders.status = 'queued'
        RETURNING orders.order_uid
      ),
      bumped AS (
        UPDATE prebot_queue_state state SET version = state.version + 1, updated_at = NOW(), updated_by = 'admin'
        FROM validation
        WHERE state.id = TRUE AND validation.version_matches AND validation.order_matches
        RETURNING state.version
      ),
      audited AS (
        INSERT INTO prebot_queue_audit (queue_version, action, changed_by, before_order_uids, after_order_uids)
        SELECT bumped.version,
          CASE ${input.action} WHEN 'fifo_restore' THEN 'fifo_restore' ELSE 'reorder' END,
          'admin', current_queue.uids,
          COALESCE((SELECT array_agg(order_uid ORDER BY position) FROM desired), '{}'::uuid[])
        FROM bumped CROSS JOIN current_queue
        RETURNING audit_id
      )
      SELECT validation.version, validation.version_matches AS "versionMatches",
        validation.order_matches AS "orderMatches",
        COALESCE((SELECT version FROM bumped), validation.version) AS "queueVersion",
        current_queue.uids AS "currentOrderUids",
        (SELECT array_agg(order_uid ORDER BY position) FROM desired) AS "desiredOrderUids"
      FROM validation CROSS JOIN current_queue LEFT JOIN audited ON TRUE
    `,
    ]);
    const outcome = result[0] as {
      version: number | string; versionMatches: boolean; orderMatches: boolean;
      queueVersion: number | string; currentOrderUids: string[]; desiredOrderUids: string[] | null;
    } | undefined;
    if (!outcome) return json({ error: { code: 'QUEUE_UPDATE_FAILED' } }, 500);
    if (!outcome.versionMatches) return json({
      error: { code: 'QUEUE_VERSION_CONFLICT', message: '대기열이 변경됐습니다. 최신 순서를 불러왔습니다.' },
      queueVersion: Number(outcome.queueVersion), orderUids: outcome.currentOrderUids,
    }, 409);
    if (!outcome.orderMatches) return json({
      error: { code: 'QUEUE_ORDER_CONFLICT', message: '현재 대기 주문을 빠짐없이 한 번씩 포함해야 합니다.' },
      queueVersion: Number(outcome.queueVersion), orderUids: outcome.currentOrderUids,
    }, 409);
    return json({ queueVersion: Number(outcome.queueVersion), orderUids: outcome.desiredOrderUids ?? [] });
  } catch (error) {
    return requestError(error);
  }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
