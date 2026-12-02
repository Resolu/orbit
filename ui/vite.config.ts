import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

/// Development proxy to the Orbit Core HTTP server (defaults from core/src/orbit/core/defaults.py).
const coreApiTarget = process.env['VITE_CORE_API_TARGET'] ?? 'http://127.0.0.1:8420'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: coreApiTarget,
        changeOrigin: false,
        // 04-05: the events WebSocket (/api/core/events) must be proxied too.
        ws: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['tests/**/*.spec.ts'],
    setupFiles: ['./tests/setup.ts'],
    css: false,
  },
})
