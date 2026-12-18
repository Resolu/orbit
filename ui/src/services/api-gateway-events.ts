/**
 * Live API Gateway events over the single administration WebSocket
 * (DEC-T05, prompt 04-04) — prompt 07-03 (CUI-901 real-time route state,
 * CUI-902 reconciliation banner).
 *
 * Narrow seam like `tools-events.ts`: only the provider lifecycle events
 * (route state follows the plugin state, CUI-901) and the API
 * reconciliation signal are forwarded. Reconnection and GET reconciliation
 * belong to the consumer (DEC-T13).
 */
import { CoreEventsClient } from '@/services/core-events'
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'

export type ApiGatewayEvent =
  | { type: 'provider.state'; pluginId: string; state: string }
  | { type: 'reconciliation'; pluginId: string }
  | { type: 'api.changed' }

export type ApiGatewayEventHandler = (event: ApiGatewayEvent) => void

export interface ApiGatewayEventSource {
  subscribe(handler: ApiGatewayEventHandler): () => void
  onResumeNeeded(callback: () => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

/** Map a raw event type to the narrow API family (null = dropped). */
export function parseApiGatewayEvent(type: string, payload: unknown): ApiGatewayEvent | null {
  if (type.startsWith('plugin.') && type.endsWith('.state.changed') && isRecord(payload)) {
    const pluginId = string(payload['plugin_id'])
    const state = string(payload['state']) ?? string(payload['new_state'])
    if (pluginId === null || state === null) return null
    return { type: 'provider.state', pluginId, state }
  }
  if (type === 'core.api.reconciliation' && isRecord(payload)) {
    const pluginId = string(payload['plugin_id'])
    return pluginId === null ? null : { type: 'reconciliation', pluginId }
  }
  if (type.startsWith('plugin.') && type.endsWith('.capability.registered')) {
    return { type: 'api.changed' }
  }
  if (type.startsWith('plugin.') && type.endsWith('.capability.withdrawn')) {
    return { type: 'api.changed' }
  }
  return null
}

/** Production source over the single 04-04 WebSocket (DEC-T05). */
export function createCoreApiEventSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): ApiGatewayEventSource {
  const handlers = new Set<ApiGatewayEventHandler>()
  const resumeCallbacks = new Set<() => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    tokenProvider: () => '',
    onEvent: (event) => {
      const parsed = parseApiGatewayEvent(event.type, event.payload)
      if (parsed === null) return
      for (const handler of handlers) handler(parsed)
    },
    onResumeNeeded: () => {
      for (const callback of resumeCallbacks) callback()
    },
    ...(webSocketFactory !== undefined ? { webSocketFactory } : {}),
  })
  client.connect()
  return {
    subscribe(handler: ApiGatewayEventHandler): () => void {
      handlers.add(handler)
      return () => {
        handlers.delete(handler)
      }
    },
    onResumeNeeded(callback: () => void): void {
      resumeCallbacks.add(callback)
    },
  }
}

