const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const path = require('node:path');
const { buildSync } = require('esbuild');

const bundle = buildSync({
  stdin: {
    contents: "export { POST as login } from './api/v1/admin/login'; export { GET as session } from './api/v1/admin/session'; export { GET as orders } from './api/v1/admin/orders';",
    resolveDir: path.resolve(__dirname, '..'),
    loader: 'ts',
  },
  bundle: true,
  platform: 'node',
  format: 'cjs',
  write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', 'require', bundle.outputFiles[0].text)(compiled, compiled.exports, require);
const { login, session, orders } = compiled.exports;
const origin = 'https://prebot.example';

test('관리자 API는 인증 없이 주문 정보를 반환하지 않는다', async () => {
  process.env.ADMIN_PASSWORD_SHA256 = createHash('sha256').update('test-password').digest('hex');
  process.env.ADMIN_SESSION_SECRET = 'test-session-secret-at-least-32-bytes-long';
  const result = await orders(new Request(`${origin}/api/v1/admin/orders`));
  assert.equal(result.status, 401);
});

test('로그인 세션은 HttpOnly 쿠키로 보호하고 위조 쿠키를 거부한다', async () => {
  process.env.ADMIN_PASSWORD_SHA256 = createHash('sha256').update('test-password').digest('hex');
  process.env.ADMIN_SESSION_SECRET = 'test-session-secret-at-least-32-bytes-long';
  const wrongOrigin = await login(new Request(`${origin}/api/v1/admin/login`, {
    method: 'POST', headers: { Origin: 'https://other.example', 'Content-Type': 'application/json' }, body: JSON.stringify({ password: 'test-password' }),
  }));
  assert.equal(wrongOrigin.status, 403);
  const wrongPassword = await login(new Request(`${origin}/api/v1/admin/login`, {
    method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json' }, body: JSON.stringify({ password: 'wrong' }),
  }));
  assert.equal(wrongPassword.status, 401);
  const accepted = await login(new Request(`${origin}/api/v1/admin/login`, {
    method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json' }, body: JSON.stringify({ password: 'test-password' }),
  }));
  assert.equal(accepted.status, 200);
  const cookie = accepted.headers.get('set-cookie');
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /SameSite=Strict/);
  assert.match(cookie, /Secure/);
  const credential = cookie.split(';')[0];
  assert.equal((await session(new Request(`${origin}/api/v1/admin/session`, { headers: { Cookie: credential } }))).status, 200);
  assert.equal((await session(new Request(`${origin}/api/v1/admin/session`, { headers: { Cookie: `${credential}x` } }))).status, 401);
});
