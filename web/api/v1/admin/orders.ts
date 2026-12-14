import type { ServerResponse } from 'node:http';
import { getDatabase, json, requestError } from '../../../src/server/jetsonApi.js';
import { adminAuthReady, isAdminAuthenticated, unauthorized } from '../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../src/server/vercelNodeAdapter.js';

export async function GET(request: Request): Promise<Response> {
  if (!adminAuthReady()) return json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, 503);
  if (!isAdminAuthenticated(request)) return unauthorized();
  try {
    const sql = getDatabase();
    const [queueRows, orders] = await sql.transaction([
      sql`SELECT version FROM prebot_queue_state WHERE id = TRUE FOR SHARE`,
      sql`
      SELECT
        o.order_uid AS "orderUid",
        o.order_id AS "orderId",
        o.status,
        o.received_at AS "receivedAt",
        o.queue_position AS "queuePosition",
        o.payload,
        latest.run_id AS "runId",
        latest.device_id AS "deviceId",
        latest.state AS "executionState",
        latest.execution_mode AS "executionMode",
        latest.claimed_at AS "claimedAt",
        latest.updated_at AS "updatedAt",
        COALESCE(events.items, '[]'::json) AS events
      FROM prebot_orders o
      LEFT JOIN LATERAL (
        SELECT e.run_id, e.device_id, e.state, e.execution_mode, e.claimed_at, e.updated_at
        FROM prebot_executions e
        WHERE e.order_uid = o.order_uid
        ORDER BY e.attempt_no DESC
        LIMIT 1
      ) latest ON TRUE
      LEFT JOIN LATERAL (
        SELECT json_agg(json_build_object(
          'eventId', ev.event_id,
          'eventType', ev.event_type,
          'reportedAt', ev.reported_at,
          'payload', ev.payload
        ) ORDER BY ev.reported_at) AS items
        FROM prebot_execution_events ev
        WHERE ev.run_id = latest.run_id
      ) events ON TRUE
      WHERE o.status = 'queued' OR o.received_at >= NOW() - INTERVAL '24 hours'
      ORDER BY
        CASE o.status
          WHEN 'failed' THEN 0
          WHEN 'needs_review' THEN 0
          WHEN 'running' THEN 1
          WHEN 'received' THEN 2
          WHEN 'claimed' THEN 3
          WHEN 'queued' THEN 0
          ELSE 5
        END,
        CASE WHEN o.status = 'queued' THEN o.queue_position END,
        o.received_at,
        o.order_uid
      `,
    ]);
    return json({ serverTime: new Date().toISOString(), queueVersion: Number(queueRows[0]?.version ?? 1), orders });
  } catch (error) {
    return requestError(error);
  }
}

export async function DELETE(request: Request): Promise<Response> {
  if (!adminAuthReady()) return json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, 503);
  if (!isAdminAuthenticated(request)) return unauthorized();
  const uid = new URL(request.url).searchParams.get('orderUid');
  if (!uid || !/^[0-9a-f-]{36}$/i.test(uid)) return json({ error: { code: 'INVALID_ORDER_UID' } }, 400);
  try {
    const sql = getDatabase();
    const eligible = await sql`
      SELECT o.order_uid
      FROM prebot_orders o
      JOIN LATERAL (
        SELECT e.state
        FROM prebot_executions e
        WHERE e.order_uid = o.order_uid
        ORDER BY e.attempt_no DESC
        LIMIT 1
      ) latest ON TRUE
      WHERE o.order_uid = ${uid}::uuid
        AND o.status = 'completed'
        AND latest.state = 'completed'
      LIMIT 1
    `;
    if (!eligible.length) return json({ error: { code: 'ORDER_NOT_COMPLETED', message: '완료된 주문만 삭제할 수 있습니다.' } }, 409);
    await sql.transaction([
      sql`DELETE FROM prebot_execution_events ev USING prebot_executions e WHERE e.order_uid = ${uid}::uuid AND ev.run_id = e.run_id`,
      sql`DELETE FROM prebot_executions WHERE order_uid = ${uid}::uuid`,
      sql`DELETE FROM prebot_orders WHERE order_uid = ${uid}::uuid AND status = 'completed'`,
    ]);
    return json({ deleted: true, orderUid: eligible[0].order_uid });
  } catch (error) { return requestError(error); }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, request.method === 'DELETE' ? 'DELETE' : 'GET', request.method === 'DELETE' ? DELETE : GET);
}

