/**
 * Single source of the Core API location (prompt 13-01, extended by 13-02).
 *
 * - **Web**: `VITE_API_BASE_URL` lets the same build target a Core served from
 *   another origin or path prefix; the default is the same-origin
 *   administration namespace `/api/core`.
 * - **Desktop (Tauri 2)**: the shell reads the Core port and the loopback
 *   token from the Core configuration at runtime (the desktop webview is not
 *   same-origin with the Core) and injects them at bootstrap through
 *   {@link configureCoreRuntime}. Consumers read {@link coreApiBase} /
 *   {@link coreEventsUrl} at call time, so the injected endpoint applies to
 *   every client and event stream without a rebuild.
 *
 * The token is the same loopback token as the web UI (OQ-05, DEC-V23); it is
 * never part of the bundle. In the browser it stays `null` (the dev proxy
 * injects it, see `ui/vite.config.ts`).
 */

/** Runtime overrides injected by the desktop shell before the app mounts. */
export interface CoreRuntimeConfig {
  /** Absolute API base, e.g. `http://127.0.0.1:8420/api/core`. */
  apiBase?: string
  /** Loopback token (OQ-05); `null` clears it. */
  token?: string | null
}

const configured = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()

/** Build-time base: `VITE_API_BASE_URL` or the same-origin default. */
const BUILD_API_BASE = (configured && configured.length > 0 ? configured : '/api/core').replace(
  /\/+$/,
  '',
)

let runtimeApiBase: string | null = null
let runtimeToken: string | null = null

function normalizeBase(value: string): string {
  return value.replace(/\/+$/, '')
}

/** Inject the desktop shell connection (no-op for the web bundle). */
export function configureCoreRuntime(config: CoreRuntimeConfig): void {
  if (config.apiBase !== undefined) runtimeApiBase = normalizeBase(config.apiBase)
  if (config.token !== undefined) runtimeToken = config.token
}

/** Test seam: drop the runtime overrides and fall back to the build value. */
export function resetCoreRuntime(): void {
  runtimeApiBase = null
  runtimeToken = null
}

/** Effective Core administration API base (runtime override wins). */
export function coreApiBase(): string {
  return runtimeApiBase ?? BUILD_API_BASE
}

/** URL of the single multiplexed events WebSocket (DEC-T05). */
export function coreEventsUrl(): string {
  return `${coreApiBase()}/events`
}

/** Loopback token injected by the desktop shell, or `null` in the browser. */
export function coreToken(): string | null {
  return runtimeToken
}

/**
 * WebSocket URL of the events channel.
 *
 * Relative URLs (web) are resolved against the page origin; absolute Core
 * URLs (desktop, `http://127.0.0.1:<port>`) are converted scheme-to-scheme.
 */
export function toWebSocketUrl(url: string): string {
  if (url.startsWith('ws://') || url.startsWith('wss://')) return url
  if (url.startsWith('http://')) return `ws://${url.slice('http://'.length)}`
  if (url.startsWith('https://')) return `wss://${url.slice('https://'.length)}`
  if (typeof window === 'undefined' || window.location === undefined) return url
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${url}`
}
