/**
 * Live notification events over the single administration WebSocket
 * (DEC-T05, prompt 04-04) — prompt 09-03 (CUI-1304/CUI-1312).
 *
 * Mirrors `permission-events.ts`: a narrow `subscribe(handler)` seam over the
 * 04-04 `CoreEventsClient`; only the notification family
 * (`core.notification.created`, `core.notification.read`,
 * `core.notification.request.resolved`) is forwarded, everything else is
 * dropped (CUI-202). Reconnection and resume belong to the events client;
 * after every resume the consumer reconciles by GET (DEC-T13).
 */
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'
import { CoreEventsClient } from '@/services/core-events'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type {
  NotificationCreatedPayload,
  NotificationReadPayload,
  NotificationRequestResolvedPayload,
} from '@/types/notifications'

export type NotificationEvent =
  | { type: 'created'; payload: NotificationCreatedPayload }
  | { type: 'read'; payload: NotificationReadPayload }
  | { type: 'request.resolved'; payload: NotificationRequestResolvedPayload }

export type NotificationEventHandler = (event: NotificationEvent) => void

export interface NotificationEventSource {
  subscribe(handler: NotificationEventHandler): () => void
  /** Register a hook fired after every reconnection (DEC-T13 GET). */
  onResumeNeeded(callback: () => void): void
  /** Optional live connection state (CONN-001..003); data is never cleared. */
  onStateChange?(callback: (state: CoreEventsConnectionState) => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function stringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((entry): entry is string => typeof entry === 'string')
}

function number(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

/** Strict parsers — a malformed payload is dropped, never propagated. */
export function parseNotificationCreated(raw: unknown): NotificationCreatedPayload | null {
  if (!isRecord(raw)) return null
  const notificationId = string(raw['notification_id'])
  const source = string(raw['source'])
  const category = string(raw['category'])
  const level = string(raw['level'])
  const priority = string(raw['priority'])
  const title = string(raw['title'])
  const createdAt = string(raw['created_at'])
  if (
    notificationId === null ||
    source === null ||
    category === null ||
    level === null ||
    priority === null ||
    title === null ||
    createdAt === null
  ) {
    return null
  }
  const body = string(raw['body']) ?? ''
  const requestState = raw['request_state'] === null ? null : string(raw['request_state'])
  return {
    notification_id: notificationId,
    source,
    category,
    level,
    priority,
    title,
    body,
    request_state: requestState,
    channels: stringArray(raw['channels']),
    aggregation_count: number(raw['aggregation_count'], 1),
    read: raw['read'] === true,
    created_at: createdAt,
    unread_count: number(raw['unread_count']),
  }
}

export function parseNotificationRead(raw: unknown): NotificationReadPayload | null {
  if (!isRecord(raw)) return null
  const ids = stringArray(raw['notification_ids'])
  if (!Array.isArray(raw['notification_ids'])) return null
  return { notification_ids: ids, unread_count: number(raw['unread_count']) }
}

export function parseRequestResolved(raw: unknown): NotificationRequestResolvedPayload | null {
  if (!isRecord(raw)) return null
  const requestId = string(raw['request_id'])
  const notificationId = string(raw['notification_id'])
  const source = string(raw['source'])
  const state = string(raw['state'])
  const resolvedAt = string(raw['resolved_at'])
  if (
    requestId === null ||
    notificationId === null ||
    source === null ||
    state === null ||
    resolvedAt === null
  ) {
    return null
  }
  return {
    request_id: requestId,
    notification_id: notificationId,
    source,
    state,
    action_id: raw['action_id'] === null ? null : string(raw['action_id']),
    answered_at: raw['answered_at'] === null ? null : string(raw['answered_at']),
    answered_by: raw['answered_by'] === null ? null : string(raw['answered_by']),
    resolved_at: resolvedAt,
    unread_count: number(raw['unread_count']),
  }
}

/** Production source over the single 04-04 WebSocket (DEC-T05). */
export function createCoreNotificationSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): NotificationEventSource {
  const handlers = new Set<NotificationEventHandler>()
  const resumeCallbacks = new Set<() => void>()
  const stateCallbacks = new Set<(state: CoreEventsConnectionState) => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    // The loopback-token plumbing arrives with the auth settings (OQ-05);
    // same-origin unauthenticated dev requests are the current default.
    tokenProvider: () => '',
    onStateChange: (state) => {
      for (const callback of stateCallbacks) callback(state)
    },
    onEvent: (event) => {
      let parsed: NotificationEvent | null = null
      if (event.type === 'core.notification.created') {
        const payload = parseNotificationCreated(event.payload)
        parsed = payload === null ? null : { type: 'created', payload }
      } else if (event.type === 'core.notification.read') {
        const payload = parseNotificationRead(event.payload)
        parsed = payload === null ? null : { type: 'read', payload }
      } else if (event.type === 'core.notification.request.resolved') {
        const payload = parseRequestResolved(event.payload)
        parsed = payload === null ? null : { type: 'request.resolved', payload }
      }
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
    subscribe(handler: NotificationEventHandler): () => void {
      handlers.add(handler)
      return () => {
        handlers.delete(handler)
      }
    },
    onResumeNeeded(callback: () => void): void {
      resumeCallbacks.add(callback)
    },
    onStateChange(callback: (state: CoreEventsConnectionState) => void): void {
      stateCallbacks.add(callback)
    },
  }
}

