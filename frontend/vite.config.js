import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development the API runs on :8100 (docker compose). Same-origin proxy keeps cookies simple.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5181,
    strictPort: true,
    proxy: {
      '/api': { target: process.env.API_URL || 'http://localhost:8100', ws: true },
    },
  },
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 1200 },
})
