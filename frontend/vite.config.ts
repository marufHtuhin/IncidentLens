import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// /api is proxied to the local backend so the app works through a dev
// tunnel exposing only the frontend port (5173 dev / 4173 preview).
// In production set VITE_API_URL to the deployed backend instead.
const proxy = {
  '/api': {
    target: 'http://127.0.0.1:8000',
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
  },
}

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, host: true, allowedHosts: true, proxy },
  preview: { port: 4173, host: true, allowedHosts: true, proxy },
})
