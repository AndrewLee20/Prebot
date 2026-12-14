import { createHash, timingSafeEqual } from 'node:crypto';
import { neon } from '@neondatabase/serverless';
import { Pool, type QueryResultRow } from 'pg';

export type DeviceContext = { deviceId: string };

export function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });
}

export function apiError(code: string, message: string, status: number): Response {
  return json({ error: { code, message } }, status);
}

export function authenticate(request: Request): DeviceContext | Response {
  const expectedToken = process.env.JETSON_DEVICE_TOKEN;
  const deviceId = process.env.JETSON_DEVICE_ID;
  const suppliedToken = request.headers.get('authorization')?.match(/^Bearer\s+(.+)$/i)?.[1];
  if (!expectedToken || !deviceId) {
    return apiError('SERVER_MISCONFIGURED', 'Jetson API 인증 환경변수가 설정되지 않았습니다.', 503);
  }
  if (!suppliedToken) {
    return new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'Bearer 인증이 필요합니다.' } }), {
      status: 401,
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'WWW-Authenticate': 'Bearer' },
    });
  }

  const expected = createHash('sha256').update(expectedToken).digest();
  const supplied = createHash('sha256').update(suppliedToken).digest();
  if (!timingSafeEqual(expected, supplied)) {
    return apiError('UNAUTHORIZED', 'Jetson API 토큰이 올바르지 않습니다.', 401);
  }
  return { deviceId };
}

export function getDatabase() {
  const url = process.env.DATABASE_URL;
  if (!url) throw new Error('DATABASE_URL is not configured');
  // Local development uses an isolated PostgreSQL instance. Production keeps
  // the existing Neon HTTP driver unless this explicit local-only switch is set.
  if (process.env.PREBOT_LOCAL_DATABASE === '1') return getLocalDatabase(url);
  return neon(url);
}

let localPool: Pool | undefined;

function getLocalDatabase(connectionString: string): any {
  if (!localPool) localPool = new Pool({ connectionString, ssl: false, max: 5 });
  const pool = localPool;
  const sql: any = (strings: TemplateStringsArray, ...values: unknown[]) => {
    const text = strings.reduce((query, part, index) => query + part + (index < values.length ? `$${index + 1}` : ''), '');
    return {
      text,
      values,
      then<TResult1 = QueryResultRow[], TResult2 = never>(
        onfulfilled?: ((value: QueryResultRow[]) => TResult1 | PromiseLike<TResult1>) | null,
        onrejected?: ((reason: unknown) => TResult2 | PromiseLike<TResult2>) | null,
      ): Promise<TResult1 | TResult2> {
        return pool.query(text, values).then((result) => result.rows).then(onfulfilled, onrejected);
      },
    };
  };
  sql.transaction = async (queries: Array<{ text: string; values: unknown[] }>) => {
    const client = await pool.connect();
    try {
      await client.query('BEGIN');
      const results = [];
      for (const query of queries) results.push((await client.query(query.text, query.values)).rows);
      await client.query('COMMIT');
      return results;
    } catch (error) {
      await client.query('ROLLBACK');
      throw error;
    } finally {
      client.release();
    }
  };
  return sql;
}

export async function readJson(request: Request, maxBytes = 16 * 1024): Promise<unknown> {
  const contentType = request.headers.get('content-type')?.toLowerCase() ?? '';
  if (!contentType.startsWith('application/json')) throw new ApiRequestError('UNSUPPORTED_MEDIA_TYPE', 'Content-Type은 application/json이어야 합니다.', 415);
  const raw = await request.text();
  if (new TextEncoder().encode(raw).byteLength > maxBytes) throw new ApiRequestError('PAYLOAD_TOO_LARGE', '요청 본문이 너무 큽니다.', 413);
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    throw new ApiRequestError('INVALID_JSON', '유효한 JSON 본문이 필요합니다.', 400);
  }
}

export class ApiRequestError extends Error {
  constructor(readonly code: string, message: string, readonly status: number) {
    super(message);
  }
}

export function requestError(error: unknown): Response {
  if (error instanceof ApiRequestError) return apiError(error.code, error.message, error.status);
  console.error('[Prebot API] Device request failed', error instanceof Error ? error.name : 'unknown');
  return apiError('INTERNAL_ERROR', '요청을 처리하지 못했습니다.', 500);
}

export function isDeviceContext(value: DeviceContext | Response): value is DeviceContext {
  return !(value instanceof Response);
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

export const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
