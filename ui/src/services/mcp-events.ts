/**
 * Live MCP events over the single administration WebSocket
 * `/api/core/events` (prompt 08-03, ui 10, CONN-001..003).
 *
 * Narrow seam like `api-gateway-events.ts`: only the session-state events
 * published by 08-02 (`core.mcp.session.state`), the MCP reconciliation
 * signal and the provider lifecycle changes are forwarded. Reconnection and
 * GET reconciliation belong to the consumer (DEC-T13); a lost link never
 * clears the displayed data (CONN-002).
 */
import { CoreEventsClient, type CoreEventsConnectionState } from '@/services/core-events'
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'

export type McpEvent =
  | {
      type: 'session.state'
      pluginId: string
      server: string
      sessionId: string
      state: string
      attempts: number
      reason: string
    }
  | { type: 'provider.state'; pluginId: string; state: string }
  | { type: 'mcp.changed' }

export type McpEventHandler = (event: McpEvent) => void

export interface McpEventSource {
  subscribe(handler: McpEventHandler): () => void
  onResumeNeeded(callback: () => void): void
  /** Link state; `closed`/`connecting` marks the data stale, never clears it. */
  onConnectionState(callback: (state: CoreEventsConnectionState) => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function number(value: unknown): number | null {
  return typeof value === 'number' ? value : null
}

/** Map a raw event type to the narrow MCP family (null = dropped). */
export function parseMcpEvent(type: string, payload: unknown): McpEvent | null {
  if (type === 'core.mcp.session.state' && isRecord(payload)) {
    const pluginId = string(payload['plugin_id'])
    const server = string(payload['server'])
    const sessionId = string(payload['session_id'])
    const state = string(payload['state'])
    if (pluginId === null || sessionId === null || state === null) return null
    return {
      type: 'session.state',
      pluginId,
      server: server ?? '',
      sessionId,
      state,
      attempts: number(payload['attempts']) ?? 0,
      reason: string(payload['reason']) ?? '',
    }
  }
  if (type.startsWith('plugin.') && type.endsWith('.state.changed') && isRecord(payload)) {
    const pluginId = string(payload['plugin_id'])
    const state = string(payload['state']) ?? string(payload['new_state'])
    if (pluginId === null || state === null) return null
    return { type: 'provider.state', pluginId, state }
  }
  if (type === 'core.mcp.reconciliation') return { type: 'mcp.changed' }
  if (type.startsWith('plugin.') && type.endsWith('.capability.registered')) {
    return { type: 'mcp.changed' }
  }
  if (type.startsWith('plugin.') && type.endsWith('.capability.withdrawn')) {
    return { type: 'mcp.changed' }
  }
  return null
}

/** Production source over the single 04-04 WebSocket (DEC-T05). */
export function createCoreMcpEventSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): McpEventSource {
  const handlers = new Set<McpEventHandler>()
  const resumeCallbacks = new Set<() => void>()
  const stateCallbacks = new Set<(state: CoreEventsConnectionState) => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    tokenProvider: () => '',
    onEvent: (event) => {
      const parsed = parseMcpEvent(event.type, event.payload)
      if (parsed === null) return
      for (const handler of handlers) handler(parsed)
    },
    onResumeNeeded: () => {
      for (const callback of resumeCallbacks) callback()
    },
    onStateChange: (state) => {
      for (const callback of stateCallbacks) callback(state)
    },
    ...(webSocketFactory !== undefined ? { webSocketFactory } : {}),
  })
  client.connect()
  return {
    subscribe(handler: McpEventHandler): () => void {
      handlers.add(handler)
      return () => {
        handlers.delete(handler)
      }
    },
    onResumeNeeded(callback: () => void): void {
      resumeCallbacks.add(callback)
    },
    onConnectionState(callback: (state: CoreEventsConnectionState) => void): void {
      stateCallbacks.add(callback)
      callback(client.getState())
    },
  }
}

