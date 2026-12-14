import {
  authenticate, getDatabase, isDeviceContext, isRecord, json, readJson, requestError,
  uuidPattern,
} from '../../../../../src/server/jetsonApi.js';
import type { ServerResponse } from 'node:http';
import { runVercelHandler, type VercelNodeRequest } from '../../../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };

type RouteContext = { params: Promise<{ runId: string }> | { runId: string } };
const eventTypes = new Set(['received', 'started', 'progress', 'warning', 'completed', 'failed']);
const progressStates = new Set(['pending', 'in_progress', 'completed', 'warning']);

export async function POST(request: Request, context: RouteContext): Promise<Response> {
  const auth = authenticate(request);
  if (!isDeviceContext(auth)) return auth;
  const { runId } = await context.params;
  if (!uuidPattern.test(runId)) return json({ error: { code: 'NOT_FOUND', message: '작업을 찾을 수 없습니다.' } }, 404);

  let body: unknown;
  try {
    body = await readJson(request, 32 * 1024);
  } catch (error) {
    return requestError(error);
  }
  if (!isRecord(body) || typeof body.event_id !== 'string' || !uuidPattern.test(body.event_id)
    || typeof body.event_type !== 'string' || !eventTypes.has(body.event_type)
    || typeof body.reported_at !== 'string'
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(body.reported_at)
    || Number.isNaN(Date.parse(body.reported_at))
    || (body.payload !== undefined && !isRecord(body.payload))) {
    return json({ error: { code: 'INVALID_EVENT', message: 'event_id, event_type, reported_at 또는 payload 형식이 올바르지 않습니다.' } }, 400);
  }
  const payload = body.payload ?? {};
  if (body.event_type === 'progress' && (!isRecord(payload)
    || typeof payload.step_id !== 'string' || !/^[a-z0-9_-]{1,64}$/i.test(payload.step_id)
    || (payload.step_label !== undefined && (typeof payload.step_label !== 'string' || payload.step_label.length > 80))
    || (typeof payload.state !== 'string' || !progressStates.has(payload.state))
    || (payload.progress !== undefined && (typeof payload.progress !== 'number' || payload.progress < 0 || payload.progress > 100)))) {
    return json({ error: { code: 'INVALID_PROGRESS', message: 'progress 이벤트에는 올바른 step_id, state, progress가 필요합니다.' } }, 400);
  }
  if (body.event_type === 'warning' && (!isRecord(payload)
    || typeof payload.code !== 'string' || !/^[A-Z0-9_-]{1,64}$/i.test(payload.code)
    || typeof payload.message !== 'string' || payload.message.length < 1 || payload.message.length > 300
    || (payload.severity !== undefined && payload.severity !== 'warning' && payload.severity !== 'critical')
    || (payload.blocking !== undefined && typeof payload.blocking !== 'boolean'))) {
    return json({ error: { code: 'INVALID_WARNING', message: 'warning 이벤트에는 올바른 code와 message가 필요합니다.' } }, 400);
  }

  try {
    const sql = getDatabase();
    const [, rows] = await sql.transaction([
      sql`SELECT run_id FROM prebot_executions WHERE run_id = ${runId}::uuid AND device_id = ${auth.deviceId} FOR UPDATE`,
      sql`
      WITH run AS MATERIALIZED (
        SELECT run_id, order_uid, device_id, state
        FROM prebot_executions
        WHERE run_id = ${runId}::uuid AND device_id = ${auth.deviceId}
      ),
      prior AS MATERIALIZED (
        SELECT event_id, run_id, device_id, event_type, reported_at, payload
        FROM prebot_execution_events
        WHERE event_id = ${body.event_id}::uuid
      ),
      valid AS MATERIALIZED (
        SELECT r.* FROM run r
        WHERE (${body.event_type} = 'received' AND r.state = 'claimed')
           OR (${body.event_type} = 'started' AND r.state = 'received')
           OR (${body.event_type} = 'completed' AND r.state = 'running')
           OR (${body.event_type} = 'failed' AND r.state IN ('claimed', 'received', 'running'))
           OR (${body.event_type} = 'progress' AND r.state = 'running')
           OR (${body.event_type} = 'warning' AND r.state IN ('claimed', 'received', 'running'))
      ),
      saved AS (
        INSERT INTO prebot_execution_events (event_id, run_id, device_id, event_type, reported_at, payload)
        SELECT ${body.event_id}::uuid, v.run_id, v.device_id, ${body.event_type}, ${body.reported_at}::timestamptz,
          ${JSON.stringify(body.payload ?? {})}::jsonb
        FROM valid v
        WHERE NOT EXISTS (SELECT 1 FROM prior)
        ON CONFLICT (event_id) DO NOTHING
        RETURNING run_id, event_type, payload
      ),
      changed AS (
        UPDATE prebot_executions e
        SET state = CASE s.event_type
          WHEN 'received' THEN 'received'
          WHEN 'started' THEN 'running'
          WHEN 'completed' THEN 'completed'
          WHEN 'failed' THEN 'failed'
        END,
        updated_at = NOW(),
        completed_at = CASE WHEN s.event_type IN ('completed', 'failed') THEN NOW() ELSE e.completed_at END
        FROM saved s
        WHERE e.run_id = s.run_id
          AND s.event_type IN ('received', 'started', 'completed', 'failed')
        RETURNING e.run_id, e.order_uid, e.state, e.updated_at
      ),
      held AS (
        UPDATE prebot_executions e
        SET state = 'needs_review', updated_at = NOW(), completed_at = NOW()
        FROM saved s
        WHERE e.run_id = s.run_id AND s.event_type = 'warning' AND s.payload->>'blocking' = 'true'
        RETURNING e.run_id, e.order_uid, e.state, e.updated_at
      ),
      touched AS (
        UPDATE prebot_executions e
        SET updated_at = NOW()
        FROM saved s
        WHERE e.run_id = s.run_id
          AND (s.event_type = 'progress' OR (s.event_type = 'warning' AND s.payload->>'blocking' IS DISTINCT FROM 'true'))
        RETURNING e.run_id, e.order_uid, e.state, e.updated_at
      ),
      order_changed AS (
        UPDATE prebot_orders o
        SET status = c.state
        FROM changed c
        WHERE o.order_uid = c.order_uid
        RETURNING o.order_uid
      ),
      held_order_changed AS (
        UPDATE prebot_orders o SET status = 'needs_review', queue_position = NULL
        FROM held h
        WHERE o.order_uid = h.order_uid
        RETURNING o.order_uid
      )
      SELECT 'accepted' AS outcome, c.run_id AS "runId", c.state, c.updated_at AS "updatedAt"
      FROM changed c
      UNION ALL
      SELECT 'accepted' AS outcome, h.run_id AS "runId", h.state, h.updated_at AS "updatedAt"
      FROM held h
      UNION ALL
      SELECT 'accepted' AS outcome, t.run_id AS "runId", t.state, t.updated_at AS "updatedAt"
      FROM touched t
      UNION ALL
      SELECT CASE
        WHEN p.run_id = ${runId}::uuid AND p.device_id = ${auth.deviceId}
          AND p.event_type = ${body.event_type}
          AND p.reported_at = ${body.reported_at}::timestamptz
          AND p.payload = ${JSON.stringify(body.payload ?? {})}::jsonb THEN 'duplicate'
        ELSE 'event_id_conflict'
      END AS outcome,
      p.run_id AS "runId", r.state, NULL::timestamptz AS "updatedAt"
      FROM prior p LEFT JOIN run r ON TRUE
      UNION ALL
      SELECT 'not_found' AS outcome, NULL::uuid AS "runId", NULL::text AS state, NULL::timestamptz AS "updatedAt"
      WHERE NOT EXISTS (SELECT 1 FROM run)
      UNION ALL
      SELECT 'invalid_transition' AS outcome, r.run_id AS "runId", r.state, NULL::timestamptz AS "updatedAt"
      FROM run r
      WHERE NOT EXISTS (SELECT 1 FROM saved) AND NOT EXISTS (SELECT 1 FROM prior)
        AND NOT EXISTS (SELECT 1 FROM changed) AND NOT EXISTS (SELECT 1 FROM touched)
    `,
    ]);
    const result = rows[0] as { outcome: string; runId: string | null; state: string | null } | undefined;
    if (!result) return json({ error: { code: 'INTERNAL_ERROR', message: '이벤트 결과를 확인하지 못했습니다.' } }, 500);
    if (result.outcome === 'not_found') return json({ error: { code: 'NOT_FOUND', message: '작업을 찾을 수 없습니다.' } }, 404);
    if (result.outcome === 'event_id_conflict') return json({ error: { code: 'EVENT_ID_CONFLICT', message: 'event_id가 이미 다른 이벤트에 사용되었습니다.' } }, 409);
    if (result.outcome === 'invalid_transition') return json({ error: { code: 'INVALID_STATE_TRANSITION', message: `현재 상태(${result.state})에서는 이 이벤트를 처리할 수 없습니다.` } }, 409);
    return json({ runId: result.runId, state: result.state, duplicate: result.outcome === 'duplicate' });
  } catch (error) {
    return requestError(error);
  }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  const runId = request.query?.runId;
  const value = Array.isArray(runId) ? runId[0] : runId ?? '';
  await runVercelHandler(request, response, 'POST', (webRequest) => POST(webRequest, { params: { runId: value } }));
}
