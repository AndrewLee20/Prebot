import type { ServerResponse } from 'node:http';
import { clearAdminCookie, sameOrigin } from '../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../src/server/vercelNodeAdapter.js';

export async function POST(request: Request): Promise<Response> {
  if (!sameOrigin(request)) return Response.json({ error: { code: 'INVALID_ORIGIN' } }, { status: 403 });
  return Response.json({ authenticated: false }, { headers: { 'Set-Cookie': clearAdminCookie(request), 'Cache-Control': 'no-store' } });
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
