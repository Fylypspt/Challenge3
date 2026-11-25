import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// While developing, the dashboard runs on Vite (port 5173) and FastAPI on port 8000.
// The proxy sends these paths to FastAPI, so the browser sees one address and the login cookie works.
// On the Raspberry Pi FastAPI serves the built dashboard itself, so this is only for development.
const BACKEND = 'http://localhost:8000'
const BACKEND_PATHS = [
  '/login',
  '/logout',
  '/me',
  '/stream',
  '/machines',
  '/today',
  '/history',
  '/savings',
  '/data-quality',
  '/settings',
  '/alerts',
  '/audit-log',
  '/health',
]

export default defineConfig({
  plugins: [svelte()],
  server: {
    proxy: Object.fromEntries(BACKEND_PATHS.map((path) => [path, BACKEND])),
  },
})
