/**
 * Live health events over the single administration WebSocket
 * (`/api/core/events`, DEC-T05) — prompt 10-02 (CUI-1103, CUI-207).
 *
 * Mirrors `navigation-events.ts`/`permission-events.ts`: a narrow seam over
 * the 04-04 :class:`CoreEventsClient`; only `plugin.<id>.health.changed`
 * payloads are strictly parsed, everything else is dropped (CUI-202).
 * Reconnection and resume belong to the events client; after every resume
 * the consumer reconciles by GET (DEC-T13) — the server never replays.
 */

import { CoreEventsClient, type CoreEventsConnectionState } from '@/services/core-events'
import type { UiEventEnvelope } from '@/types/core-api'
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'

export interface HealthChangedPayload {
  plugin_id: string
  status: string
  previous_status: string | null
  cause: string | null
  incident_id: string | null
  consecutive_failures: number
}

export interface MonitoringEventsConnection {
  subscribe(handler: (event: UiEventEnvelope) => void): () => void
  onStateChange(handler: (state: CoreEventsConnectionState) => void): () => void
  /** Reconciliation hook fired after every reconnection (DEC-T13). */
  onResumeNeeded?(handler: () => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Strict parser of the `plugin.<id>.health.changed` payload. */
export function parseHealthChanged(raw: unknown): HealthChangedPayload | null {
  if (!isRecord(raw)) return null
  const pluginId = raw['plugin_id']
  const status = raw['status']
  if (typeof pluginId !== 'string' || pluginId.length === 0) return null
  if (typeof status !== 'string' || status.length === 0) return null
  const previous = raw['previous_status']
  const cause = raw['cause']
  const incidentId = raw['incident_id']
  return {
    plugin_id: pluginId,
    status,
    previous_status: typeof previous === 'string' ? previous : null,
    cause: typeof cause === 'string' ? cause : null,
    incident_id: typeof incidentId === 'string' ? incidentId : null,
    consecutive_failures:
      typeof raw['consecutive_failures'] === 'number' ? raw['consecutive_failures'] : 0,
  }
}

/** True for the health family the monitoring page consumes. */
export function isHealthEvent(type: string): boolean {
  return type.startsWith('plugin.') && type.endsWith('.health.changed')
}

/** Production connection over the 04-04 WebSocket. */
export function createCoreMonitoringEvents(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): MonitoringEventsConnection & { client: CoreEventsClient } {
  const subscribers = new Set<(event: UiEventEnvelope) => void>()
  const stateSubscribers = new Set<(state: CoreEventsConnectionState) => void>()
  const resumeSubscribers = new Set<() => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    // The loopback-token plumbing arrives with the auth settings (OQ-05);
    // same-origin unauthenticated dev requests are the current default.
    tokenProvider: () => '',
    onEvent: (event) => {
      for (const subscriber of subscribers) subscriber(event)
    },
    onStateChange: (state) => {
      for (const subscriber of stateSubscribers) subscriber(state)
    },
    onResumeNeeded: () => {
      for (const subscriber of resumeSubscribers) subscriber()
    },
    ...(webSocketFactory !== undefined ? { webSocketFactory } : {}),
  })
  return {
    client,
    subscribe(handler) {
      subscribers.add(handler)
      return () => subscribers.delete(handler)
    },
    onStateChange(handler) {
      stateSubscribers.add(handler)
      return () => stateSubscribers.delete(handler)
    },
    onResumeNeeded(handler) {
      resumeSubscribers.add(handler)
    },
  }
}

