import type { ServerResponse } from 'node:http';
import { getDatabase, json, requestError } from '../../../../src/server/jetsonApi.js';
import { adminAuthReady, isAdminAuthenticated, unauthorized } from '../../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export async function POST(request: Request): Promise<Response> {
  if (!adminAuthReady()) return json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, 503);
  if (!isAdminAuthenticated(request)) return unauthorized();
  let body: unknown;
  try { body = await request.json(); } catch { return json({ error: { code: 'INVALID_JSON' } }, 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return json({ error: { code: 'INVALID_REQUEST' } }, 400);
  const input = body as { orderUid?: unknown; expectedVersion?: unknown; confirmRestocked?: unknown };
  if (typeof input.orderUid !== 'string' || !uuidPattern.test(input.orderUid)
    || !Number.isSafeInteger(input.expectedVersion) || Number(input.expectedVersion) < 1
    || input.confirmRestocked !== true) return json({ error: { code: 'INVALID_REQUEST', message: '재고 보충 확인과 최신 대기열 버전이 필요합니다.' } }, 400);
  try {
    const sql = getDatabase();
    const [, outcomeRows] = await sql.transaction([
      sql`SELECT version FROM prebot_queue_state WHERE id = TRUE FOR UPDATE`,
      sql`
      WITH version_row AS MATERIALIZED (
        SELECT version FROM prebot_queue_state WHERE id = TRUE
      ),
      target AS MATERIALIZED (
        SELECT o.order_uid FROM prebot_orders o
        JOIN LATERAL (SELECT e.state FROM prebot_executions e WHERE e.order_uid = o.order_uid ORDER BY e.attempt_no DESC LIMIT 1) latest ON TRUE
        WHERE o.order_uid = ${input.orderUid}::uuid AND o.status = 'needs_review' AND latest.state = 'needs_review'
        FOR UPDATE OF o
      ),
      queue_before AS MATERIALIZED (
        SELECT COALESCE(array_agg(order_uid ORDER BY queue_position, received_at, order_uid), '{}'::uuid[]) AS uids
        FROM prebot_orders WHERE status = 'queued'
      ),
      current_version AS MATERIALIZED (
        SELECT version, version = ${Number(input.expectedVersion)}::bigint AS matches FROM version_row
      ),
      reactivated AS (
        UPDATE prebot_orders o SET status = 'queued', queue_position = (SELECT COALESCE(MAX(queue_position), 0) + 1 FROM prebot_orders WHERE status = 'queued')
        FROM target, current_version
        WHERE o.order_uid = target.order_uid AND current_version.matches
        RETURNING o.order_uid, o.queue_position
      ),
      bumped AS (
        UPDATE prebot_queue_state SET version = version + 1, updated_at = NOW(), updated_by = 'admin'
        WHERE id = TRUE AND EXISTS (SELECT 1 FROM reactivated) RETURNING version
      ),
      audited AS (
        INSERT INTO prebot_queue_audit (queue_version, action, changed_by, before_order_uids, after_order_uids)
        SELECT bumped.version, 'reactivate', 'admin', queue_before.uids,
          queue_before.uids || reactivated.order_uid
        FROM bumped CROSS JOIN queue_before CROSS JOIN reactivated RETURNING audit_id
      )
      SELECT current_version.version AS "queueVersion", current_version.matches AS "versionMatches",
        EXISTS(SELECT 1 FROM target) AS "targetExists", reactivated.order_uid AS "orderUid",
        COALESCE((SELECT version FROM bumped), current_version.version) AS "resultVersion"
      FROM current_version LEFT JOIN reactivated ON TRUE LEFT JOIN audited ON TRUE
      `,
    ]);
    const result = outcomeRows[0] as { queueVersion: number | string; resultVersion: number | string; versionMatches: boolean; targetExists: boolean; orderUid: string | null } | undefined;
    if (!result) return json({ error: { code: 'REACTIVATION_FAILED' } }, 500);
    if (!result.versionMatches) return json({ error: { code: 'QUEUE_VERSION_CONFLICT', message: '대기열이 변경됐습니다. 최신 순서를 불러왔습니다.' }, queueVersion: Number(result.resultVersion) }, 409);
    if (!result.targetExists) return json({ error: { code: 'ORDER_NOT_HELD', message: '재활성화할 수 있는 보류 주문이 아닙니다.' } }, 409);
    return json({ orderUid: result.orderUid, queueVersion: Number(result.resultVersion), reactivated: true });
  } catch (error) { return requestError(error); }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
