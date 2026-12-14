import {
  authenticate, getDatabase, isDeviceContext, isRecord, json, readJson, requestError,
  uuidPattern,
} from '../../../../src/server/jetsonApi.js';
import type { ServerResponse } from 'node:http';
import { runVercelHandler, type VercelNodeRequest } from '../../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };

export async function POST(request: Request): Promise<Response> {
  const auth = authenticate(request);
  if (!isDeviceContext(auth)) return auth;

  let body: unknown;
  try {
    body = await readJson(request);
  } catch (error) {
    return requestError(error);
  }
  if (!isRecord(body) || typeof body.claim_request_id !== 'string' || !uuidPattern.test(body.claim_request_id)
    || (body.execution_mode !== undefined && body.execution_mode !== 'transport_test' && body.execution_mode !== 'simulation')) {
    return json({ error: { code: 'INVALID_REQUEST', message: 'claim_request_id에 UUID가 필요합니다.' } }, 400);
  }
  const executionMode = body.execution_mode === 'simulation' ? 'simulation' : 'transport_test';

  try {
    const sql = getDatabase();
    const [, , result] = await sql.transaction([
      sql`SELECT pg_advisory_xact_lock(hashtextextended(${auth.deviceId}, 0))`,
      sql`SELECT version FROM prebot_queue_state WHERE id = TRUE FOR UPDATE`,
      sql`
      WITH
      prior_claim AS MATERIALIZED (
        SELECT e.run_id, e.order_uid, e.attempt_no, e.execution_mode, e.state, o.payload
        FROM prebot_executions e
        JOIN prebot_orders o ON o.order_uid = e.order_uid
        WHERE e.device_id = ${auth.deviceId}
          AND e.claim_request_id = ${body.claim_request_id}::uuid
        LIMIT 1
      ),
      device_busy AS MATERIALIZED (
        SELECT 1
        FROM prebot_executions e
        WHERE e.device_id = ${auth.deviceId}
          AND e.state IN ('claimed', 'received', 'running')
        LIMIT 1
      ),
      queue_before AS MATERIALIZED (
        SELECT COALESCE(array_agg(order_uid ORDER BY queue_position, received_at, order_uid), '{}'::uuid[]) AS uids
        FROM prebot_orders WHERE status = 'queued'
      ),
      next_order AS MATERIALIZED (
        SELECT o.order_uid, o.payload, o.queue_position,
          COALESCE((SELECT MAX(old.attempt_no) + 1 FROM prebot_executions old WHERE old.order_uid = o.order_uid), 1) AS attempt_no
        FROM prebot_orders o
        WHERE o.status = 'queued'
          AND NOT EXISTS (SELECT 1 FROM prior_claim)
          AND NOT EXISTS (SELECT 1 FROM device_busy)
        ORDER BY o.queue_position, o.received_at, o.order_uid
        FOR UPDATE OF o SKIP LOCKED
        LIMIT 1
      ),
      inserted AS (
        INSERT INTO prebot_executions (order_uid, attempt_no, device_id, claim_request_id, execution_mode, state)
        SELECT order_uid, attempt_no, ${auth.deviceId}, ${body.claim_request_id}::uuid, ${executionMode}, 'claimed'
        FROM next_order
        RETURNING run_id, order_uid, attempt_no, execution_mode, state
      ),
      order_update AS (
        UPDATE prebot_orders o SET status = 'claimed', queue_position = NULL
        FROM inserted i
        WHERE o.order_uid = i.order_uid
        RETURNING o.order_uid
      ),
      bumped AS (
        UPDATE prebot_queue_state state SET version = state.version + 1, updated_at = NOW(), updated_by = ${`device:${auth.deviceId}`}
        WHERE state.id = TRUE AND EXISTS (SELECT 1 FROM inserted)
        RETURNING state.version
      ),
      audited AS (
        INSERT INTO prebot_queue_audit (queue_version, action, changed_by, before_order_uids, after_order_uids)
        SELECT bumped.version, 'claimed', ${`device:${auth.deviceId}`}, queue_before.uids,
          array_remove(queue_before.uids, inserted.order_uid)
        FROM inserted CROSS JOIN bumped CROSS JOIN queue_before
        RETURNING audit_id
      )
      SELECT run_id AS "runId", order_uid AS "orderUid", attempt_no AS "attemptNo",
        execution_mode AS "executionMode", state,
        payload AS order
      FROM prior_claim
      UNION ALL
      SELECT i.run_id AS "runId", i.order_uid AS "orderUid", i.attempt_no AS "attemptNo",
        i.execution_mode AS "executionMode", i.state,
        n.payload AS order
      FROM inserted i
      JOIN next_order n ON n.order_uid = i.order_uid
      LEFT JOIN audited ON TRUE
      LIMIT 1
    `,
    ]);
    if (!result.length) return new Response(null, { status: 204, headers: { 'Cache-Control': 'no-store' } });
    return json(result[0]);
  } catch (error) {
    return requestError(error);
  }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
