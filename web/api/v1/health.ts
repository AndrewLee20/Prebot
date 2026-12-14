import type { ServerResponse } from 'node:http';
import { runVercelHandler, type VercelNodeRequest } from '../../src/server/vercelNodeAdapter.js';

export const config = { api: { bodyParser: false } };

export async function GET(): Promise<Response> {
  return Response.json(
    { status: 'ok', service: 'prebot-api', version: 1 },
    { headers: { 'Cache-Control': 'no-store' } },
  );
}

export default async function handler(request: VercelNodeRequest, response: ServerResponse): Promise<void> {
  await runVercelHandler(request, response, 'GET', GET);
}
