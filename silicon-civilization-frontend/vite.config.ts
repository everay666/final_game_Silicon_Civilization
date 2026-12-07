import { defineConfig } from 'vite';
const proxy = {
  '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false },
  '/ws': { target: 'ws://127.0.0.1:8765', ws: true, changeOrigin: false },
};
export default defineConfig({
  server: { proxy, watch: { ignored: ['**/.*.tmpdir/**', '**/*.tmpdir/**'] } },
  preview: { proxy },
});
