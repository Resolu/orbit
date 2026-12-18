/**
 * Desktop host bridge (13-02, Tauri 2 shell).
 *
 * The shared Vue frontend is 100% the same in the browser and in the desktop
 * shell. The only difference is this module: when the Tauri IPC bridge is
 * present, the shell exposes strictly host-level capabilities that the Core
 * API cannot provide while the Core is stopped (start/stop it) or that are
 * purely local (open a directory) — the DEC-T02 justification of
 * technology/05 §4. Everything acting *on* a running Core still goes through
 * the common API.
 *
 * No Tauri npm package is added to the web UI: the typed bridge below calls
 * the IPC surface the Tauri 2 webview installs (`window.__TAURI_INTERNALS__`),
 * so the web bundle stays dependency-free and a browser simply reports "not
 * a desktop host".
 */
import { coreApiBase, coreToken } from '@/services/api-base'
import { compareVersionStrings, isVersionInRange } from '@/services/semver'

export interface CoreStatus {
  running: boolean
  pid: number | null
}

export interface CoreConnection {
  /** Absolute API base, e.g. `http://127.0.0.1:8420/api/core`. */
  apiBase: string
  /** Multiplexed events WebSocket URL. */
  eventsUrl: string
  host: string
  port: number
  /** Loopback token (OQ-05), `null` when the Core has not written it yet. */
  token: string | null
  /** Resolved Orbit home (ORBIT_HOME or the platform default). */
  home: string
}

export interface ClientInfo {
  appVersion: string
  /** Inclusive lower bound of the supported Core versions. */
  coreMinVersion: string
  /** Exclusive upper bound of the supported Core versions. */
  coreMaxVersionExclusive: string
}

/** Host commands exposed by `desktop/src-tauri` (snake-free IPC names). */
export type HostCommand =
  | 'core_status'
  | 'start_core'
  | 'stop_core'
  | 'core_connection'
  | 'open_orbit_home'
  | 'open_logs'
  | 'open_plugins'
  | 'client_info'

/** Error raised when a host capability is unavailable (browser or test). */
export class DesktopHostError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'DesktopHostError'
  }
}

/** Minimal surface of the Tauri 2 IPC bridge (the webview installs it). */
export interface TauriInvokeBridge {
  invoke<T>(command: string, args?: Record<string, unknown>): Promise<T>
}

function bridge(): TauriInvokeBridge | null {
  if (typeof window === 'undefined') return null
  return (window.__TAURI_INTERNALS__ as TauriInvokeBridge | undefined) ?? null
}

/** Whether the bundle runs inside the desktop shell. */
export function isDesktopHost(): boolean {
  const mode = import.meta.env.VITE_APP_MODE
  if (mode === 'desktop') return true
  if (mode === 'web') return false
  return bridge() !== null
}

/** Invoke a host command; rejects with a typed error outside the shell. */
export async function invokeHost<T>(
  command: HostCommand,
  args: Record<string, unknown> = {},
): Promise<T> {
  const ipc = bridge()
  if (ipc === null) {
    throw new DesktopHostError(`Host command "${command}" requires the desktop shell`)
  }
  return ipc.invoke<T>(command, args)
}

export const coreStatus = (): Promise<CoreStatus> => invokeHost<CoreStatus>('core_status')
export const startCore = (): Promise<CoreStatus> => invokeHost<CoreStatus>('start_core')
export const stopCore = (): Promise<CoreStatus> => invokeHost<CoreStatus>('stop_core')
export const coreConnection = (): Promise<CoreConnection> =>
  invokeHost<CoreConnection>('core_connection')
export const clientInfo = (): Promise<ClientInfo> => invokeHost<ClientInfo>('client_info')
export const openOrbitHome = (): Promise<void> => invokeHost<void>('open_orbit_home')
export const openLogs = (): Promise<void> => invokeHost<void>('open_logs')
export const openPlugins = (): Promise<void> => invokeHost<void>('open_plugins')

export interface DesktopRuntimeConfig {
  apiBase: string
  token: string | null
}

/**
 * Bootstrap of the desktop mode: read the Core endpoint and loopback token
 * from the shell configuration. Returns `null` in the browser or when the
 * shell cannot read the configuration (the app then mounts offline and the
 * offline banner offers to start the Core).
 */
export async function desktopBootstrap(): Promise<DesktopRuntimeConfig | null> {
  if (!isDesktopHost()) return null
  try {
    const connection = await coreConnection()
    return { apiBase: connection.apiBase, token: connection.token }
  } catch {
    return null
  }
}

export type CompatibilityVerdict = 'compatible' | 'too-old' | 'too-new' | 'unknown'

/** Compare a discovered Core version against the client's supported range. */
export function evaluateCompatibility(
  coreVersion: string | null,
  info: Pick<ClientInfo, 'coreMinVersion' | 'coreMaxVersionExclusive'> | null,
): CompatibilityVerdict {
  if (coreVersion === null || info === null) return 'unknown'
  const inRange = isVersionInRange(
    coreVersion,
    info.coreMinVersion,
    info.coreMaxVersionExclusive,
  )
  if (inRange === null) return 'unknown'
  if (inRange) return 'compatible'
  const order = compareVersionStrings(coreVersion, info.coreMinVersion)
  return order !== null && order < 0 ? 'too-old' : 'too-new'
}

export interface CoreVersionReport {
  coreVersion: string | null
  verdict: CompatibilityVerdict
  /** Bounds compiled into the desktop client (display only). */
  minVersion: string | null
  maxVersionExclusive: string | null
}

/**
 * Discovery of the running Core version through the common API
 * (`GET /api/core/version`, DEC-T02) and compatibility verdict. Never throws:
 * an unreachable or malformed Core yields `coreVersion: null`.
 */
export async function checkCoreCompatibility(
  fetchImpl: typeof fetch = globalThis.fetch,
): Promise<CoreVersionReport> {
  let info: ClientInfo | null = null
  try {
    info = await clientInfo()
  } catch {
    info = null
  }
  let coreVersion: string | null = null
  try {
    const headers = new Headers({ Accept: 'application/json' })
    const token = coreToken()
    if (token !== null && token !== '') headers.set('Authorization', `Bearer ${token}`)
    const response = await fetchImpl(`${coreApiBase()}/version`, { headers })
    if (response.ok) {
      const payload: unknown = await response.json()
      if (
        typeof payload === 'object' &&
        payload !== null &&
        typeof (payload as { core_version?: unknown }).core_version === 'string'
      ) {
        coreVersion = (payload as { core_version: string }).core_version
      }
    }
  } catch {
    coreVersion = null
  }
  return {
    coreVersion,
    verdict: evaluateCompatibility(coreVersion, info),
    minVersion: info?.coreMinVersion ?? null,
    maxVersionExclusive: info?.coreMaxVersionExclusive ?? null,
  }
}
