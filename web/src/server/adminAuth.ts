import { createHash, createHmac, timingSafeEqual } from 'node:crypto';

const lifetimeSeconds = 12 * 60 * 60;
const productionCookie = '__Host-prebot_admin';
const developmentCookie = 'prebot_admin_dev';

function configured() {
  return /^[a-f0-9]{64}$/i.test(process.env.ADMIN_PASSWORD_SHA256 ?? '')
    && (process.env.ADMIN_SESSION_SECRET?.length ?? 0) >= 32;
}

function cookieName(request: Request) {
  return new URL(request.url).protocol === 'https:' ? productionCookie : developmentCookie;
}

function secureEqual(left: string, right: string) {
  const a = Buffer.from(left);
  const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

function signature(expires: number) {
  return createHmac('sha256', process.env.ADMIN_SESSION_SECRET!).update(`prebot-admin:v1:${expires}`).digest('base64url');
}

export function isAdminAuthenticated(request: Request) {
  if (!configured()) return false;
  const token = request.headers.get('cookie')?.split(';').map((part) => part.trim())
    .find((part) => part.startsWith(`${cookieName(request)}=`))?.split('=')[1];
  if (!token) return false;
  const match = /^v1\.(\d{10})\.([A-Za-z0-9_-]{43})$/.exec(token);
  if (!match) return false;
  const expires = Number(match[1]);
  const now = Math.floor(Date.now() / 1000);
  return expires > now && expires <= now + lifetimeSeconds && secureEqual(match[2], signature(expires));
}

export function verifyAdminPassword(password: string) {
  if (!configured()) return false;
  const digest = createHash('sha256').update(password).digest('hex');
  return secureEqual(digest, process.env.ADMIN_PASSWORD_SHA256!);
}

export function adminAuthReady() {
  return configured();
}

export function adminCookie(request: Request) {
  const expires = Math.floor(Date.now() / 1000) + lifetimeSeconds;
  const secure = new URL(request.url).protocol === 'https:' ? '; Secure' : '';
  return `${cookieName(request)}=v1.${expires}.${signature(expires)}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${lifetimeSeconds}${secure}`;
}

export function clearAdminCookie(request: Request) {
  const secure = new URL(request.url).protocol === 'https:' ? '; Secure' : '';
  return `${cookieName(request)}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0${secure}`;
}

export function sameOrigin(request: Request) {
  const origin = request.headers.get('origin');
  return !!origin && origin === new URL(request.url).origin;
}

export function unauthorized() {
  return Response.json({ error: { code: 'ADMIN_AUTH_REQUIRED', message: '관리자 로그인이 필요합니다.' } },
    { status: 401, headers: { 'Cache-Control': 'no-store' } });
}
