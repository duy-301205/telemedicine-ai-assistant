import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

const repoRoot = fileURLToPath(new URL('../', import.meta.url));

export default defineConfig(({ command, mode, isPreview }) => {
  const tls =
    command === 'serve' && mode === 'development' && !isPreview
      ? loadEnv(mode, repoRoot, 'LOCAL_HTTPS_')
      : {};
  const cert = tls.LOCAL_HTTPS_CERT_FILE;
  const key = tls.LOCAL_HTTPS_KEY_FILE;
  if (Boolean(cert) !== Boolean(key)) {
    throw new Error('Set both LOCAL_HTTPS_CERT_FILE and LOCAL_HTTPS_KEY_FILE in .env.local.');
  }

  return {
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      https:
        cert && key
          ? {
              cert: readFileSync(resolve(repoRoot, cert)),
              key: readFileSync(resolve(repoRoot, key)),
            }
          : undefined,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
    preview: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
    },
  };
});
