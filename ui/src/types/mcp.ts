/**
 * MCP gateway administration contract (prompt 08-03, ui 10).
 *
 * Mirrors the Core projection of `/api/core/mcp`: the two roles stay in
 * distinct collections (CUI-1001), the external session state follows
 * CONN-001..003 and no secret value is ever part of the payload
 * (CUI-1003) — only environment **names** and their update timestamp.
 */

export type McpExposureStatus = 'available' | 'paused' | 'withdrawn'
export type McpSessionState = 'connected' | 'disconnected' | 'reconnecting'
export type McpClientState = 'active' | 'inactive' | 'revoked'

export interface McpProvider {
  plugin_id: string
  plugin_name: string | null
  plugin_state: string
}

export interface McpEntry {
  kind: 'tool' | 'resource' | 'prompt' | string
  name: string
  ref: string
  version: string | null
  description: string
  input_schema: Record<string, unknown>
  output_schema: Record<string, unknown>
}

export interface McpGrant {
  grant_id: string
  consumer: string
  capability: string
  state: string
  granted_at: string
}

export interface McpCall {
  timestamp: string
  principal: string
  object: string
  result: string
}

export interface McpExposure {
  plugin_id: string
  provider: McpProvider
  status: McpExposureStatus
  tools: number
  resources: number
  prompts: number
}

export interface McpExposureDetail extends McpExposure {
  entries: McpEntry[]
  grants: McpGrant[]
  recent_calls: McpCall[]
}

export interface McpServer {
  plugin_id: string
  plugin_name: string | null
  plugin_state: string
  session_id: string
  server: string
  transport: string
  command: string[]
  /** Environment variable names only, never values (CUI-1003). */
  env_keys: string[]
  env_updated_at: string | null
  state: McpSessionState
  attempts: number
  max_attempts: number
  pid: number | null
  uptime_seconds: number | null
  tools: string[] | null
  last_error: string | null
  permission: string | null
  errors_24h: number
  /**
   * UI-only: the row was stopped in this view and is kept visible as
   * disconnected (CUI-1002: the data is never cleared on disconnection).
   * The Core never sends this field.
   */
  retained?: boolean
}

export interface McpClientToken {
  present: boolean
  /** Only ever a mask; no token value crosses the API (OQ-05). */
  masked: string | null
  revocable: boolean
}

export interface McpClient {
  name: string
  principal: string
  transport: string
  token: McpClientToken
  grants_active: number
  grants_total: number
  last_used: string | null
  state: McpClientState
}

export interface McpError {
  timestamp: string
  principal: string
  plugin_id: string | null
  server: string | null
  session_id: string | null
  mcp_error: string | null
  orbit_code: string
  result: string
  message: string
}

export interface McpOverview {
  gateway_state: string
  exposure: McpExposure[]
  servers: McpServer[]
  clients: McpClient[]
  errors: McpError[]
}

export interface McpSessionAction {
  plugin_id: string
  session_id: string
  action: 'stop' | 'reconnect' | string
  state: string
  request_id: string
}

export interface McpClientRevoke {
  client: McpClient
  revoked_grants: number
  request_id: string
}
