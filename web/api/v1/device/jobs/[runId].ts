import { authenticate, getDatabase, isDeviceContext, json, requestError, uuidPattern } from '../../../../src/server/jetsonApi.js';
import type { ServerResponse } from 'node:http';
import { runVercelHandler, type VercelNodeRequest } from '../../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };

type RouteContext = { params: Promise<{ runId: string }> | { runId: string } };

export async function GET(request: Request, context: RouteContext): Promise<Response> {
  const auth = authenticate(request);
  if (!isDeviceContext(auth)) return auth;
  const { runId } = await context.params;
  if (!uuidPattern.test(runId)) return json({ error: { code: 'NOT_FOUND', message: '작업을 찾을 수 없습니다.' } }, 404);

  try {
    const sql = getDatabase();
    const rows = await sql`
      SELECT e.run_id AS "runId", e.order_uid AS "orderUid", e.attempt_no AS "attemptNo",
        e.execution_mode AS "executionMode", e.state, e.claimed_at AS "claimedAt",
        e.updated_at AS "updatedAt", o.payload AS order
      FROM prebot_executions e
      JOIN prebot_orders o ON o.order_uid = e.order_uid
      WHERE e.run_id = ${runId}::uuid AND e.device_id = ${auth.deviceId}
      LIMIT 1
    `;
    return rows.length ? json(rows[0]) : json({ error: { code: 'NOT_FOUND', message: '작업을 찾을 수 없습니다.' } }, 404);
  } catch (error) {
    return requestError(error);
  }
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  const runId = request.query?.runId;
  const value = Array.isArray(runId) ? runId[0] : runId ?? '';
  await runVercelHandler(request, response, 'GET', (webRequest) => GET(webRequest, { params: { runId: value } }));
}
