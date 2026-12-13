/**
 * MCP page projections (prompt 08-03, ui 10).
 *
 * Pure helpers: the page only **reveals** what the Core projects. The
 * session state is never invented locally (CONN-001..003), the error
 * mapping is the one of arch. 13 §7 returned by the Core, and no helper
 * ever touches a secret value (CUI-1003).
 */
import type { FunctionalState } from '@/components/ds/types'
import type {
  McpClient,
  McpError,
  McpExposureStatus,
  McpServer,
  McpSessionState,
} from '@/types/mcp'

/** Canonical connection states (CONN-001); anything else is `disconnected`. */
export function connectionStateOf(state: string): McpSessionState {
  if (state === 'connected' || state === 'reconnecting') return state
  return 'disconnected'
}

/** Status Indicator mapping of a connection state (COLOR-STATE-001). */
export function functionalStateOf(state: string): FunctionalState {
  const connection = connectionStateOf(state)
  if (connection === 'connected') return 'completed'
  if (connection === 'reconnecting') return 'pending'
  return 'failed'
}

/** Exposure availability → status indicator / badge tone. */
export function exposureStateOf(status: McpExposureStatus): FunctionalState {
  if (status === 'available') return 'running'
  if (status === 'paused') return 'pending'
  return 'offline'
}

/** Human uptime (`2 h 14`, `40 s`) of a connected session. */
export function uptimeLabel(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return ''
  const total = Math.max(0, Math.round(seconds))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, '0')}`
  if (minutes > 0) return `${minutes} min`
  return `${total} s`
}

/**
 * Merge one live session-state event into the displayed rows: the row is
 * updated in place, never dropped (CUI-1002: at disconnection the data
 * stays visible, marked stale). An unknown session is appended with the
 * facts the event carries.
 */
export function mergeSessionState(rows: readonly McpServer[], event: {
  pluginId: string
  server: string
  sessionId: string
  state: string
  attempts: number
}): McpServer[] {
  let found = false
  const next = rows.map((row) => {
    if (row.session_id !== event.sessionId) return row
    found = true
    return {
      ...row,
      state: connectionStateOf(event.state),
      attempts: event.attempts,
    }
  })
  if (!found) {
    next.push({
      plugin_id: event.pluginId,
      plugin_name: null,
      plugin_state: 'absent',
      session_id: event.sessionId,
      server: event.server,
      transport: 'stdio',
      command: [],
      env_keys: [],
      env_updated_at: null,
      state: connectionStateOf(event.state),
      attempts: event.attempts,
      max_attempts: 0,
      pid: null,
      uptime_seconds: null,
      tools: null,
      last_error: null,
      permission: null,
      errors_24h: 0,
    })
  }
  return next
}

/** Errors of one external session (side panel list). */
export function errorsOfServer(errors: readonly McpError[], server: McpServer): McpError[] {
  return errors.filter(
    (error) =>
      error.session_id === server.session_id ||
      (error.plugin_id === server.plugin_id && error.server === server.server),
  )
}

/**
 * The arch. 13 §7 mapping, mirrored for the UI legend. The row code always
 * comes from the Core; this table only documents the mapping.
 */
export const MCP_ERROR_MAPPING: readonly { mcp: string; orbit: string }[] = [
  { mcp: 'MethodNotFound', orbit: 'NOT_FOUND' },
  { mcp: 'InvalidParams', orbit: 'VALIDATION_FAILED' },
  { mcp: 'plugin stopped', orbit: 'CAPABILITY_UNAVAILABLE' },
  { mcp: 'permission refused', orbit: 'PERMISSION_DENIED' },
]

/** Does a client still hold an active authorization? */
export function clientIsActive(client: McpClient): boolean {
  return client.state === 'active' && client.grants_active > 0
}

/** Search over a server row (server, consumer, transport, state). */
export function serverMatches(server: McpServer, term: string): boolean {
  const query = term.trim().toLowerCase()
  if (query === '') return true
  return [
    server.server,
    server.plugin_id,
    server.plugin_name ?? '',
    server.transport,
    server.state,
  ].some((value) => value.toLowerCase().includes(query))
}
