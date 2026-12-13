import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

/// Development proxy to the Orbit Core HTTP server (defaults from core/src/orbit/core/defaults.py).
const coreApiTarget = process.env['VITE_CORE_API_TARGET'] ?? 'http://127.0.0.1:8420'

/**
 * 04-08 — dev-only loopback-token injection (OQ-05/DEC-V23).
 *
 * The Core refuses every unauthenticated request (API-AUTH-001). The UI
 * bundle stays unauthenticated by default (the token plumbing arrives with
 * the auth settings surface, OQ-05); the **dev server** reads the token
 * file the Core generated at `<ORBIT_HOME>/state/loopback-token` (mode
 * 0600, same user) and stamps the `Authorization` header on the proxied
 * HTTP requests and WebSocket handshakes. This is developer tooling: it
 * never weakens the Core and never puts the token in the bundle.
 */
const coreTokenFile =
  process.env['VITE_CORE_TOKEN_FILE'] ??
  `${process.env['ORBIT_HOME'] ?? `${process.env['HOME'] ?? ''}/.orbit`}/state/loopback-token`

function readCoreToken(): string | null {
  try {
    return readFileSync(coreTokenFile, 'utf8').trim() || null
  } catch {
    return null
  }
}

let cachedToken: string | null | undefined

function coreToken(): string | null {
  if (cachedToken === undefined) cachedToken = readCoreToken()
  return cachedToken
}

/**
 * 13-01 — deployment under an arbitrary path (DEC-T04): the static build is
 * served by the Core at `/` by default; set `VITE_BASE_PATH=/ui/` to publish
 * it under a prefix. Asset URLs in `index.html` are rewritten accordingly.
 */
const basePath = process.env['VITE_BASE_PATH'] ?? '/'

export default defineConfig({
  base: basePath,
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
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            const token = coreToken()
            if (token !== null) proxyReq.setHeader('Authorization', `Bearer ${token}`)
          })
          proxy.on('proxyReqWs', (proxyReq) => {
            const token = coreToken()
            if (token !== null) proxyReq.setHeader('Authorization', `Bearer ${token}`)
          })
          // 04-08: when the Core is down, the proxy must fail at the
          // NETWORK level (socket destroyed), not answer an HTTP 500: the
          // UI Host distinguishes "Core unreachable" (offline banner) from
          // "invalid response" (shell error) — a dead Core is unreachable,
          // exactly as when the Host is served by the Core itself.
          proxy.on('error', (_error, _req, res) => {
            const socket = res as { destroy?: () => void; socket?: { destroy?: () => void } }
            if (typeof socket.destroy === 'function') socket.destroy()
            else if (socket.socket && typeof socket.socket.destroy === 'function')
              socket.socket.destroy()
          })
        },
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
