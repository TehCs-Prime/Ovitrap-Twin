import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// `npm run build` puts the finished pages in the server's static folder.
// `npm run dev` shows changes at once and takes its data from the server on port 8000.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  build: { outDir: '../cloud/app/static', emptyOutDir: true, chunkSizeWarningLimit: 1500 },
});
