/**
 * Live permission events over the single administration WebSocket (DEC-T05,
 * prompt 04-04) — prompt 05-04 (CUI-304 badge, inline updates, CUI-317
 * revalidation).
 *
 * Mirrors `navigation-events.ts`: a narrow `subscribe(handler)` seam over
 * the 04-04 `CoreEventsClient`; only the permission-family events are
 * forwarded (`core.grant.changed`, `core.access.request.created`,
 * `core.access.request.decided`), everything else is dropped (CUI-202).
 * Reconnection and resume belong to the events client; after every resume
 * the consumer reconciles by GET (DEC-T13) — never from a replay.
 */
import { coreEventsUrl, toWebSocketUrl } from '@/services/api-base'
import { CoreEventsClient } from '@/services/core-events'
import type {
  AccessRequestCreatedPayload,
  AccessRequestDecidedPayload,
  GrantChangedPayload,
} from '@/types/core-api'

export type PermissionEvent =
  | { type: 'grant.changed'; payload: GrantChangedPayload }
  | { type: 'request.created'; payload: AccessRequestCreatedPayload }
  | { type: 'request.decided'; payload: AccessRequestDecidedPayload }

export type PermissionEventHandler = (event: PermissionEvent) => void
export type Unsubscribe = () => void

export interface PermissionEventSource {
  subscribe(handler: PermissionEventHandler): () => void
  /** Register a hook fired after every reconnection (DEC-T13 GET). */
  onResumeNeeded(callback: () => void): void
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function optionalString(value: unknown): string | null | undefined {
  return value === null || typeof value === 'string' ? (value as string | null) : undefined
}

/** Strict parsers — a malformed payload is dropped, never propagated. */
export function parseGrantChanged(raw: unknown): GrantChangedPayload | null {
  if (!isRecord(raw)) return null
  const grantId = string(raw['grant_id'])
  const consumer = string(raw['consumer'])
  const provider = string(raw['provider'])
  const capability = string(raw['capability'])
  const state = string(raw['state'])
  const action = string(raw['action'])
  if (grantId === null || consumer === null || capability === null) return null
  if (provider === null || state === null || action === null) return null
  return { grant_id: grantId, consumer, provider, capability, state, action }
}

export function parseRequestCreated(raw: unknown): AccessRequestCreatedPayload | null {
  if (!isRecord(raw)) return null
  const requestId = string(raw['request_id'])
  const consumer = string(raw['consumer'])
  const capability = string(raw['capability'])
  const reason = string(raw['reason'])
  const createdAt = string(raw['created_at'])
  if (requestId === null || consumer === null || capability === null) return null
  if (reason === null || createdAt === null) return null
  return {
    request_id: requestId,
    consumer,
    capability,
    reason,
    created_at: createdAt,
  }
}

export function parseRequestDecided(raw: unknown): AccessRequestDecidedPayload | null {
  if (!isRecord(raw)) return null
  const requestId = string(raw['request_id'])
  const consumer = string(raw['consumer'])
  const capability = string(raw['capability'])
  const decision = raw['decision']
  const decidedBy = string(raw['decided_by'])
  const grantId = optionalString(raw['grant_id'])
  if (requestId === null || consumer === null || capability === null) return null
  if (decision !== 'granted' && decision !== 'rejected') return null
  if (decidedBy === null || grantId === undefined) return null
  return {
    request_id: requestId,
    consumer,
    capability,
    decision,
    decided_by: decidedBy,
    grant_id: grantId,
  }
}

/** Production source over the single 04-04 WebSocket (DEC-T05). */
export function createCorePermissionSource(
  url = coreEventsUrl(),
  webSocketFactory?: ConstructorParameters<typeof CoreEventsClient>[0]['webSocketFactory'],
): PermissionEventSource {
  const handlers = new Set<PermissionEventHandler>()
  const resumeCallbacks = new Set<() => void>()
  const client = new CoreEventsClient({
    url: toWebSocketUrl(url),
    // The loopback-token plumbing arrives with the auth settings (OQ-05);
    // same-origin unauthenticated dev requests are the current default.
    tokenProvider: () => '',
    onEvent: (event) => {
      let parsed: PermissionEvent | null = null
      if (event.type === 'core.grant.changed') {
        const payload = parseGrantChanged(event.payload)
        parsed = payload === null ? null : { type: 'grant.changed', payload }
      } else if (event.type === 'core.access.request.created') {
        const payload = parseRequestCreated(event.payload)
        parsed = payload === null ? null : { type: 'request.created', payload }
      } else if (event.type === 'core.access.request.decided') {
        const payload = parseRequestDecided(event.payload)
        parsed = payload === null ? null : { type: 'request.decided', payload }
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
    subscribe(handler: PermissionEventHandler): () => void {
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

