import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

const routes = [
  ['/api/v1/orders', '/api/v1/orders.ts'],
  ['/api/v1/admin/login', '/api/v1/admin/login.ts'],
  ['/api/v1/admin/logout', '/api/v1/admin/logout.ts'],
  ['/api/v1/admin/session', '/api/v1/admin/session.ts'],
  ['/api/v1/admin/orders', '/api/v1/admin/orders.ts'],
  ['/api/v1/admin/orders/reactivate', '/api/v1/admin/orders/reactivate.ts'],
  ['/api/v1/admin/queue', '/api/v1/admin/queue.ts'],
  ['/api/v1/device/jobs/claim', '/api/v1/device/jobs/claim.ts'],
  ['/api/v1/health', '/api/v1/health.ts'],
] as const;

function localApi(): Plugin {
  return {
    name: 'prebot-local-api',
    configureServer(server) {
      server.middlewares.use(async (incoming, outgoing, next) => {
        if (!incoming.url?.startsWith('/api/')) return next();
        try {
          const pathname = new URL(incoming.url, 'http://localhost').pathname;
          let modulePath: string | undefined;
          let params: Record<string, string> | undefined;
          for (const [route, file] of routes) {
            if (route === pathname) { modulePath = file; break; }
          }
          const jobMatch = pathname.match(/^\/api\/v1\/device\/jobs\/([^/]+)(\/events)?$/);
          if (!modulePath && jobMatch) {
            params = { runId: decodeURIComponent(jobMatch[1]) };
            modulePath = jobMatch[2]
              ? '/api/v1/device/jobs/[runId]/events.ts'
              : '/api/v1/device/jobs/[runId].ts';
          }
          if (!modulePath) {
            outgoing.statusCode = 404;
            outgoing.setHeader('Content-Type', 'application/json; charset=utf-8');
            outgoing.end(JSON.stringify({ error: { code: 'NOT_FOUND' } }));
            return;
          }

          const route = await server.ssrLoadModule(modulePath) as Record<string, unknown>;
          const method = (incoming.method ?? 'GET').toUpperCase();
          const handler = route[method] as ((request: Request, context?: unknown) => Promise<Response>) | undefined;
          if (!handler) {
            outgoing.statusCode = 405;
            outgoing.setHeader('Allow', Object.keys(route).filter((key) => ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].includes(key)).join(', '));
            outgoing.end();
            return;
          }

          const chunks: Buffer[] = [];
          if (method !== 'GET' && method !== 'HEAD') {
            for await (const chunk of incoming) chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
          }
          const headers = new Headers();
          for (const [key, value] of Object.entries(incoming.headers)) {
            if (Array.isArray(value)) headers.set(key, value.join(', '));
            else if (value !== undefined) headers.set(key, value);
          }
          const origin = `http://${incoming.headers.host ?? 'localhost:5173'}`;
          const request = new Request(new URL(incoming.url, origin), {
            method,
            headers,
            body: method === 'GET' || method === 'HEAD' ? undefined : Buffer.concat(chunks),
          });
          const response = await handler(request, params ? { params } : undefined);
          outgoing.statusCode = response.status;
          response.headers.forEach((value, key) => {
            if (key.toLowerCase() !== 'set-cookie') outgoing.setHeader(key, value);
          });
          const cookies = response.headers.getSetCookie();
          if (cookies.length) outgoing.setHeader('set-cookie', cookies);
          outgoing.end(Buffer.from(await response.arrayBuffer()));
        } catch (error) {
          server.config.logger.error(`[Prebot local API] ${error instanceof Error ? error.message : 'request failed'}`);
          if (!outgoing.headersSent) {
            outgoing.statusCode = 500;
            outgoing.setHeader('Content-Type', 'application/json; charset=utf-8');
          }
          outgoing.end(JSON.stringify({ error: { code: 'LOCAL_API_ERROR' } }));
        }
      });
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  for (const [key, value] of Object.entries(env)) {
    if (process.env[key] === undefined) process.env[key] = value;
  }
  const plugins: Plugin[] = [...react()];
  if (env.PREBOT_LOCAL_DATABASE === '1' || process.env.PREBOT_LOCAL_DATABASE === '1') plugins.push(localApi());
  return {
    plugins,
    server: { host: true },
  };
});
