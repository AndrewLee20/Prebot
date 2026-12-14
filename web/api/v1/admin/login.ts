import type { ServerResponse } from 'node:http';
import { adminAuthReady, adminCookie, sameOrigin, verifyAdminPassword } from '../../../src/server/adminAuth.js';
import { runVercelHandler, type VercelNodeRequest } from '../../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };

export async function POST(request: Request): Promise<Response> {
  if (!sameOrigin(request)) return Response.json({ error: { code: 'INVALID_ORIGIN' } }, { status: 403 });
  if (!adminAuthReady()) return Response.json({ error: { code: 'ADMIN_AUTH_UNAVAILABLE' } }, { status: 503 });
  if (!request.headers.get('content-type')?.toLowerCase().startsWith('application/json')) return Response.json({ error: { code: 'INVALID_CONTENT_TYPE' } }, { status: 415 });
  let body: unknown;
  try {
    const raw = await request.text();
    if (raw.length > 1024) return Response.json({ error: { code: 'PAYLOAD_TOO_LARGE' } }, { status: 413 });
    body = JSON.parse(raw) as unknown;
  } catch {
    return Response.json({ error: { code: 'INVALID_JSON' } }, { status: 400 });
  }
  const password = typeof body === 'object' && body !== null && !Array.isArray(body) && 'password' in body ? body.password : null;
  if (typeof password !== 'string' || password.length > 256 || !verifyAdminPassword(password)) {
    return Response.json({ error: { code: 'INVALID_CREDENTIALS', message: '비밀번호를 확인해 주세요.' } }, { status: 401, headers: { 'Cache-Control': 'no-store' } });
  }
  return Response.json({ authenticated: true }, { headers: { 'Set-Cookie': adminCookie(request), 'Cache-Control': 'no-store' } });
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'POST', POST);
}
