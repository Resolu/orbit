/**
 * Permissions domain service (prompt 05-04, ui 08).
 *
 * Pure projection helpers over the Core projections of arch. 12 §6/§7:
 * the CUI-801 renderings of the grant states (``suspended`` → ``offline``
 * with its explanation, ``revoked`` → ``cancelled`` with the revocation
 * timestamp — never renamed in the data, never removed from the list), the
 * live application of the ``core.grant.changed`` /
 * ``core.access.request.*`` events (DEC-T05 channel) and the pending-count
 * derivation feeding the sidebar badge (CUI-304 — access requests only).
 *
 * No authorization logic lives here (CUI-1701): every effect is applied
 * and journalised Core-side; this module only reflects what the Core
 * returns and publishes.
 */
import type {
  AccessRequest,
  AccessRequestCreatedPayload,
  AccessRequestDecidedPayload,
  AuditEntry,
  Grant,
  GrantChangedPayload,
} from '@/types/core-api'

/** Functional-state rendering of a grant (CUI-801, COLOR-STATE-001). */
export interface GrantStateView {
  /** The canonical functional state rendered by the Status Indicator. */
  uiState: 'running' | 'offline' | 'cancelled'
  labelKey: string
  /** CUI-801 explanation rendered under/next to the state. */
  explanationKey: string | null
}

/** CUI-801: suspended → offline + explanation; revoked → cancelled + ts. */
export function grantStateView(grant: Grant): GrantStateView {
  if (grant.state === 'active') {
    return { uiState: 'running', labelKey: 'permissions.state.active', explanationKey: null }
  }
  if (grant.state === 'suspended') {
    return {
      uiState: 'offline',
      labelKey: 'permissions.state.suspended',
      explanationKey: 'permissions.state.suspended.explanation',
    }
  }
  return {
    uiState: 'cancelled',
    labelKey: 'permissions.state.revoked',
    explanationKey: 'permissions.state.revoked.explanation',
  }
}

/** The timestamp shown for a `revoked` rendering (CUI-801). */
export function grantStateTimestamp(grant: Grant): string | null {
  if (grant.state === 'revoked') return grant.revoked_at
  if (grant.state === 'suspended') return grant.suspended_at
  return null
}

/**
 * Apply one `core.grant.changed` event to a grant list: an unknown grant is
 * inserted (grant from the modal on another client), a known one is updated
 * in place — inline update, never a full reload (STATE-004).
 */
export function applyGrantChanged(
  grants: readonly Grant[],
  payload: GrantChangedPayload,
): Grant[] {
  const index = grants.findIndex((grant) => grant.grant_id === payload.grant_id)
  if (index < 0) return [...grants]
  const current = grants[index]
  if (current === undefined) return [...grants]
  const updated: Grant = {
    ...current,
    state: payload.state as Grant['state'],
    updated_at: new Date().toISOString(),
    revoked_at: payload.state === 'revoked' ? new Date().toISOString() : current.revoked_at,
  }
  const next = [...grants]
  next[index] = updated
  return next
}

/**
 * Apply one `core.access.request.created` event: the pending request joins
 * the list (live, ANIM-011 — only the new element animates).
 */
export function applyRequestCreated(
  requests: readonly AccessRequest[],
  payload: AccessRequestCreatedPayload,
): AccessRequest[] {
  if (requests.some((request) => request.request_id === payload.request_id)) return [...requests]
  const request: AccessRequest = {
    request_id: payload.request_id,
    consumer: payload.consumer,
    capability: payload.capability,
    reason: payload.reason,
    state: 'pending',
    created_at: payload.created_at,
    updated_at: payload.created_at,
    decided_at: null,
    decided_by: null,
    grant_id: null,
  }
  return [request, ...requests]
}

/**
 * Apply one `core.access.request.decided` event (CUI-804): the request
 * moves to `granted`/`rejected` and stays consultable — never removed.
 */
export function applyRequestDecided(
  requests: readonly AccessRequest[],
  payload: AccessRequestDecidedPayload,
): AccessRequest[] {
  return requests.map((request) =>
    request.request_id === payload.request_id
      ? {
          ...request,
          state: payload.decision,
          decided_at: new Date().toISOString(),
          decided_by: payload.decided_by,
          grant_id: payload.grant_id,
          updated_at: new Date().toISOString(),
        }
      : request,
  )
}

/** CUI-304: the sidebar badge counts the pending **access requests** only. */
export function countPendingRequests(requests: readonly AccessRequest[]): number {
  return requests.filter((request) => request.state === 'pending').length
}

/** Recent audit entries of one grant object (detail side panel, ui 08 §3). */
export function grantAuditTrail(entries: readonly AuditEntry[], grant: Grant): AuditEntry[] {
  return entries.filter(
    (entry) =>
      entry.object === grant.capability &&
      (entry.principal === grant.consumer ||
        (entry.details['grant_id'] ?? null) === grant.grant_id),
  )
}

/** Consumer principal of a plugin id (the modal free-input normalisation). */
export function pluginPrincipal(pluginId: string): string {
  return pluginId.startsWith('plugin:') ? pluginId : `plugin:${pluginId}`
}
