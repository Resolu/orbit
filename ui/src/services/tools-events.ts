/**
 * Live tool events over the single administration WebSocket (DEC-T05,
 * prompt 04-04) — prompt 06-03 (CUI-602 withdrawal, live access counts).
 *
 * Mirrors `permission-events.ts`: a narrow `subscribe(handler)` seam over
 * the 04-04 `CoreEventsClient`. Only the tool-family events are forwarded
 * (`plugin.*.capability.registered/withdrawn`, the provider lifecycle
 * events that precede a withdrawal, `core.grant.changed`,
 * `core.access.request.*` and `core.tool.recommended`); everything else
 * is dropped (CUI-202). Reconnection and resume belong to the events
 * client; after every resume the consumer reconciles by GET (DEC-T13) —
 * never from a replay.
 */
import { CoreEventsClient } from '@/services/core-events'
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'

export type ToolEvent =
  | { type: 'capability.registered'; pluginId: string; capabilityRef: string }
  | { type: 'capability.withdrawn'; pluginId: string; capabilityRef: string }
  | { type: 'provider.stopping'; pluginId: string }
  | { type: 'provider.stopped'; pluginId: string }
  | { type: 'provider.state'; pluginId: string; state: string }
  | { type: 'grant.changed'; capability: string }
  | { type: 'request.changed'; capability: string }
  | { type: 'tool.recommended'; pluginId: string }

export type ToolEventHandler = (event: ToolEvent) => void
export type Unsubscribe = () => void

export interface ToolEventSource {
  subscribe(handler: ToolEventHandler): () => void
  /** Register a hook fired after every reconnection (DEC-T13 GET). */
  onResumeNeeded(callback: () => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

/** Strict parsers — a malformed payload is dropped, never propagated. */
export function parseCapabilityEvent(raw: unknown): { pluginId: string; capabilityRef: string } | null {
  if (!isRecord(raw)) return null
  const pluginId = string(raw['plugin_id'])
  const capabilityRef = string(raw['capability_ref'])
  if (pluginId === null || capabilityRef === null) return null
  return { pluginId, capabilityRef }
}

export function parseStoppingEvent(raw: unknown): { pluginId: string } | null {
  if (!isRecord(raw)) return null
  const pluginId = string(raw['plugin_id'])
  return pluginId === null ? null : { pluginId }
}

export function parseStateChangedEvent(raw: unknown): { pluginId: string; state: string } | null {
  if (!isRecord(raw)) return null
  const pluginId = string(raw['plugin_id'])
  const state = string(raw['state']) ?? string(raw['new_state'])
  if (pluginId === null || state === null) return null
  return { pluginId, state }
}

export function parseGrantChangedEvent(raw: unknown): { capability: string } | null {
  if (!isRecord(raw)) return null
  const capability = string(raw['capability'])
  return capability === null ? null : { capability }
}

export function parseRequestEvent(raw: unknown): { capability: string } | null {
  if (!isRecord(raw)) return null
  const capability = string(raw['capability'])
  return capability === null ? null : { capability }
}

export function parseToolRecommendedEvent(raw: unknown): { pluginId: string } | null {
  if (!isRecord(raw)) return null
  const pluginId = string(raw['plugin_id'])
  return pluginId === null ? null : { pluginId }
}

/** Map a raw event type to the narrow tool family (null = dropped). */
export function parseToolEvent(type: string, payload: unknown): ToolEvent | null {
  if (type.startsWith('plugin.') && type.endsWith('.capability.registered')) {
    const parsed = parseCapabilityEvent(payload)
    return parsed === null
      ? null
      : { type: 'capability.registered', pluginId: parsed.pluginId, capabilityRef: parsed.capabilityRef }
  }
  if (type.startsWith('plugin.') && type.endsWith('.capability.withdrawn')) {
    const parsed = parseCapabilityEvent(payload)
    return parsed === null
      ? null
      : { type: 'capability.withdrawn', pluginId: parsed.pluginId, capabilityRef: parsed.capabilityRef }
  }
  if (type.startsWith('plugin.') && type.endsWith('.stopping')) {
    const parsed = parseStoppingEvent(payload)
    return parsed === null ? null : { type: 'provider.stopping', pluginId: parsed.pluginId }
  }
  if (type.startsWith('plugin.') && type.endsWith('.stopped')) {
    const parsed = parseStoppingEvent(payload)
    return parsed === null ? null : { type: 'provider.stopped', pluginId: parsed.pluginId }
  }
  if (type.startsWith('plugin.') && type.endsWith('.state.changed')) {
    const parsed = parseStateChangedEvent(payload)
    return parsed === null
      ? null
      : { type: 'provider.state', pluginId: parsed.pluginId, state: parsed.state }
  }
  if (type === 'core.grant.changed') {
    const parsed = parseGrantChangedEvent(payload)
    return parsed === null ? null : { type: 'grant.changed', capability: parsed.capability }
  }
  if (type === 'core.access.request.created' || type === 'core.access.request.decided') {
    const parsed = parseRequestEvent(payload)
    return parsed === null ? null : { type: 'request.changed', capability: parsed.capability }
  }
  if (type === 'core.tool.recommended') {
    const parsed = parseToolRecommendedEvent(payload)
    return parsed === null ? null : { type: 'tool.recommended', pluginId: parsed.pluginId }
  }
  return null
}

/** Production source over the single 04-04 WebSocket (DEC-T05). */
export function createCoreToolSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): ToolEventSource {
  const handlers = new Set<ToolEventHandler>()
  const resumeCallbacks = new Set<() => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    // The loopback-token plumbing arrives with the auth settings (OQ-05);
    // same-origin unauthenticated dev requests are the current default.
    tokenProvider: () => '',
    onEvent: (event) => {
      const parsed = parseToolEvent(event.type, event.payload)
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
    subscribe(handler: ToolEventHandler): () => void {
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

