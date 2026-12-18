/**
 * UI-side seam for the `ui.navigation.changed` events published by the Core
 * `UiBridge` (03-02).
 *
 * 04-03 deliberately contains no transport: the WebSocket delivery of Core
 * events is 04-04 (`/api/core/events`). The host only depends on this narrow
 * `subscribe(handler)` contract, so the future transport can be injected
 * without polling and without touching navigation state (CUI-308).
 */
import type { NavigationEventPayload } from '@/types/navigation'
import { CoreEventsClient } from '@/services/core-events'
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'

export type NavigationEventHandler = (event: NavigationEventPayload) => void
export type Unsubscribe = () => void

export interface NavigationEventSource {
  subscribe(handler: NavigationEventHandler): Unsubscribe
}

/** No-op source used until 04-04 wires the Core event stream. */
export const NOOP_NAVIGATION_SOURCE: NavigationEventSource = {
  subscribe: () => () => {},
}

/**
 * Production source over the single 04-04 WebSocket (prompt 04-07 §5.6):
 * only the `ui.navigation.changed` events of the UiBridge (03-02) feed the
 * navigation registry — the payload is strictly parsed and anything else is
 * dropped (CUI-202). Reconnection/resume are owned by the events client.
 */
export function createCoreNavigationSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): NavigationEventSource {
  const handlers = new Set<NavigationEventHandler>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    // The loopback-token plumbing arrives with the auth settings (OQ-05);
    // same-origin unauthenticated dev requests are the current default.
    tokenProvider: () => '',
    onEvent: (event) => {
      if (event.type !== 'ui.navigation.changed') return
      const payload = parseNavigationEvent(event.payload)
      if (payload === null) return
      for (const handler of handlers) handler(payload)
    },
    ...(webSocketFactory !== undefined ? { webSocketFactory } : {}),
  })
  client.connect()
  return {
    subscribe(handler: NavigationEventHandler): Unsubscribe {
      handlers.add(handler)
      return () => {
        handlers.delete(handler)
      }
    },
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function optionalString(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

/**
 * Strict parser for the Core payload. A malformed event is ignored rather
 * than injected into the registry, mirroring the health endpoint policy
 * (CUI-202). The shape is exactly `RegisteredView.as_payload` (03-02).
 */
export function parseNavigationEvent(raw: unknown): NavigationEventPayload | null {
  if (!isRecord(raw)) return null
  const operation = raw['operation']
  const pluginId = raw['plugin_id']
  const viewId = raw['view_id']
  const label = raw['label']
  const route = raw['route']
  const section = raw['section']
  const shortcuts = raw['shortcuts']
  const uiVersion = raw['ui_version']
  // Additive 15-02 fields: an older Core payload without them stays
  // declarative (WEB-001), never an implicit web view.
  const renderer = raw['renderer'] ?? 'declarative'
  const webEntry = raw['web_entry'] ?? null
  if (operation !== 'added' && operation !== 'removed') return null
  if (typeof pluginId !== 'string' || pluginId.length === 0) return null
  if (typeof viewId !== 'string' || viewId.length === 0) return null
  if (typeof label !== 'string' || label.trim().length === 0) return null
  if (typeof route !== 'string' || !route.startsWith('/')) return null
  if (typeof section !== 'string' || section.trim().length === 0) return null
  if (!Array.isArray(shortcuts) || !shortcuts.every((item) => typeof item === 'string')) {
    return null
  }
  if (typeof uiVersion !== 'string') return null
  if (!optionalString(raw['icon'])) return null
  if (!optionalString(raw['permission'])) return null
  if (!optionalString(raw['title'])) return null
  if (!optionalString(raw['description'])) return null
  if (renderer !== 'declarative' && renderer !== 'web') return null
  if (!optionalString(webEntry)) return null
  if (renderer === 'web' && (typeof webEntry !== 'string' || webEntry.length === 0)) return null
  return {
    operation,
    plugin_id: pluginId,
    view_id: viewId,
    label,
    icon: raw['icon'] as string | null,
    route,
    section,
    permission: raw['permission'] as string | null,
    title: raw['title'] as string | null,
    description: raw['description'] as string | null,
    shortcuts: shortcuts as string[],
    ui_version: uiVersion,
    renderer,
    web_entry: webEntry as string | null,
  }
}
