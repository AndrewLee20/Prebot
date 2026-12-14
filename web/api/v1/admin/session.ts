import type { ServerResponse } from 'node:http';
import { adminAuthReady, isAdminAuthenticated, unauthorized } from '../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../src/server/vercelNodeAdapter.js';

export async function GET(request: Request): Promise<Response> {
  if (!adminAuthReady()) return Response.json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, { status: 503 });
  if (!isAdminAuthenticated(request)) return unauthorized();
  return Response.json({ authenticated: true }, { headers: { 'Cache-Control': 'no-store' } });
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'GET', GET);
}
