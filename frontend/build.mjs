import { build, createServer, preview } from 'vite';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const root = dirname(fileURLToPath(import.meta.url));
const config = {
  configFile: false,
  root,
  base: '/portal/',
  esbuild: { jsx: 'automatic', tsconfigRaw: { compilerOptions: { jsx: 'react-jsx', target: 'ES2020' } } },
  build: { outDir: resolve(root, '../app/portal_dist'), emptyOutDir: true },
  server: { host: '127.0.0.1', proxy: { '/static': 'http://127.0.0.1:8000', '/inquiries': 'http://127.0.0.1:8000', '/portal-api': 'http://127.0.0.1:8000', '/portal-admin': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' } },
  preview: { host: '127.0.0.1', port: 5174, proxy: { '/static': 'http://127.0.0.1:8000', '/inquiries': 'http://127.0.0.1:8000', '/portal-api': 'http://127.0.0.1:8000', '/portal-admin': 'http://127.0.0.1:8000' } },
  optimizeDeps: { esbuildOptions: { tsconfigRaw: { compilerOptions: { jsx: 'react-jsx', target: 'ES2020' } } } },
};
if (process.argv[2] === 'dev') {
  const server = await createServer(config);
  await server.listen();
  server.printUrls();
} else if (process.argv[2] === 'preview') {
  const server = await preview(config);
  server.printUrls();
} else {
  await build(config);
}
