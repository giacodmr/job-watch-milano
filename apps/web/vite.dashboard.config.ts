// Separate local application. No Worker proxy, shared public files or production output.
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  root: 'src/dashboard-v2',
  publicDir: false,
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5192, strictPort: true },
  build: { outDir: '../../.dashboard-build', emptyOutDir: true, sourcemap: false },
});
