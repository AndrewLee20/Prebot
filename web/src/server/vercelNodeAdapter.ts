import type { IncomingMessage, ServerResponse } from 'node:http';
import { apiError } from './jetsonApi.js';

export type VercelNodeRequest = IncomingMessage & {
  body?: unknown;
  query?: Record<string, string | string[] | undefined>;
};

export async function toWebRequest(request: VercelNodeRequest): Promise<Request> {
  const headers = new Headers();
  for (const [name, value] of Object.entries(request.headers)) {
    if (Array.isArray(value)) headers.set(name, value.join(', '));
    else if (value !== undefined) headers.set(name, value);
  }

  const host = headers.get('host') ?? 'localhost';
  const forwardedProto = headers.get('x-forwarded-proto')?.split(',')[0]?.trim();
  const protocol = forwardedProto || 'http';
  const url = new URL(request.url ?? '/', `${protocol}://${host}`);
  const method = request.method ?? 'GET';
  let body: BodyInit | undefined;

  if (method !== 'GET' && method !== 'HEAD') {
    if (request.body !== undefined) {
      if (typeof request.body === 'string') body = request.body;
      else if (Buffer.isBuffer(request.body)) body = new Uint8Array(request.body);
      else body = JSON.stringify(request.body);
    } else {
      const chunks: Buffer[] = [];
      for await (const chunk of request) chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
      const rawBody = Buffer.concat(chunks);
      if (rawBody.byteLength) body = new Uint8Array(rawBody);
    }
  }

  return new Request(url, { method, headers, ...(body === undefined ? {} : { body }) });
}

export async function writeWebResponse(response: Response, target: ServerResponse): Promise<void> {
  target.statusCode = response.status;
  response.headers.forEach((value, name) => target.setHeader(name, value));
  target.end(Buffer.from(await response.arrayBuffer()));
}

export async function runVercelHandler(
  request: VercelNodeRequest,
  response: ServerResponse,
  allowedMethod: string,
  handler: (webRequest: Request) => Promise<Response>,
): Promise<void> {
  if (request.method !== allowedMethod) {
    await writeWebResponse(apiError('METHOD_NOT_ALLOWED', '지원하지 않는 HTTP 메서드입니다.', 405), response);
    return;
  }
  try {
    await writeWebResponse(await handler(await toWebRequest(request)), response);
  } catch (error) {
    console.error('[Prebot API] Vercel handler failed', error instanceof Error ? error.name : 'unknown');
    await writeWebResponse(apiError('INTERNAL_ERROR', '요청을 처리하지 못했습니다.', 500), response);
  }
}
