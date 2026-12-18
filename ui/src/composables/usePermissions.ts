/**
 * `/permissions` page controller (prompt 05-04, ui 08).
 *
 * Responsibilities:
 * - the three datasets of the tabs — grants (every state, CUI-801), access
 *   requests (pending first, CUI-804) and the read-only authorization audit
 *   (CUI-805) — loaded from the 05-03/05-04 admin endpoints only;
 * - live updates from the single WebSocket (`core.grant.changed`,
 *   `core.access.request.*`): inline row updates and the pending counter
 *   feeding the sidebar badge (CUI-304); reconciliation by GET after every
 *   reconnection (DEC-T13);
 * - the human decisions (grant, revoke, request grant/reject) applied
 * Core-side with typed errors surfaced as explicit states, never raw
 * technical failures (CUI-1703, ERR-005);
 * - filters, search (COMP-SEARCH-001) and pagination of the grants table.
 *
 * No authorization logic lives here (CUI-1701/806): the UI reflects and
 * relays, the Core applies and journals.
 */
import { computed, ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import {
  applyGrantChanged,
  applyRequestCreated,
  applyRequestDecided,
  countPendingRequests,
} from '@/services/permissions'
import type {
  AccessRequest,
  AdminCapability,
  AuditEntry,
  Grant,
} from '@/types/core-api'
import { translate } from '@/i18n'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'

/** Sources consumed by the permissions page — the 05-03/05-04 contract. */
export interface PermissionsApi {
  listGrants(filters?: {
    state?: string
    consumer?: string
    provider?: string
    capability?: string
  }): Promise<{ items: Grant[]; total: number }>
  createGrant(input: {
    consumer: string
    capability: string
    reason?: string
    scope?: Record<string, unknown>
    dangerous_confirmed?: boolean
  }): Promise<{ grant: Grant }>
  revokeGrant(grantId: string): Promise<{ grant: Grant }>
  listPermissionCapabilities(): Promise<{ items: AdminCapability[]; total: number }>
  listAccessRequests(filters?: {
    state?: string
    consumer?: string
  }): Promise<{ items: AccessRequest[]; total: number }>
  grantAccessRequest(
    requestId: string,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<{ request: AccessRequest; grant_id: string | null }>
  rejectAccessRequest(requestId: string): Promise<{ request: AccessRequest; grant_id: string | null }>
  queryPermissionsAudit(filters?: {
    action?: string
    principal?: string
    limit?: number
  }): Promise<{ items: AuditEntry[]; total: number }>
}

export interface PermissionsEventsConnection {
  subscribe(handler: (event: unknown) => void): () => void
  onResumeNeeded(handler: () => void): void
}

export interface UsePermissionsOptions {
  api?: PermissionsApi
  events?: PermissionsEventsConnection | null
  /** Restrict every dataset to one consumer (plugin detail tab, 05 §3.1). */
  consumer?: string
}

export const GRANT_PAGE_SIZES: readonly number[] = [20, 50, 100]
export const GRANT_DEFAULT_PAGE_SIZE = 50

export function usePermissions(options: UsePermissionsOptions = {}) {
  const api: PermissionsApi =
    options.api ?? (new CoreAdminApiClient({ tokenProvider: () => null }) as PermissionsApi)
  const events = options.events === undefined ? null : options.events
  const consumerFilter = options.consumer ?? null
  const navigation = useNavigationStore()
  const toasts = useToastStore()
  const viewPermissions = useViewPermissionsStore()

  const loading = ref(true)
  const loadFailed = ref(false)
  const grants = ref<Grant[]>([])
  const requests = ref<AccessRequest[]>([])
  const audit = ref<AuditEntry[]>([])
  const capabilities = ref<AdminCapability[]>([])
  const auditLoading = ref(false)
  const auditLoadFailed = ref(false)
  const connectionState = ref<'idle' | 'connecting' | 'open' | 'closed'>('idle')

  // ---- filters (header of the grants tab, ui 08 §2) -----------------------
  const searchQuery = ref('')
  const stateFilter = ref<string>('')
  const kindFilter = ref<string>('')
  const consumerDropdownFilter = ref<string>('')
  const providerFilter = ref<string>('')
  const pageSize = ref(GRANT_DEFAULT_PAGE_SIZE)
  const pageIndex = ref(0)

  const pendingCount = computed(() => countPendingRequests(requests.value))

  async function load(): Promise<void> {
    loading.value = grants.value.length === 0 && requests.value.length === 0
    try {
      const [grantsResponse, requestsResponse] = await Promise.all([
        api.listGrants(
          consumerFilter === null ? undefined : { consumer: consumerFilter },
        ),
        api.listAccessRequests(
          consumerFilter === null ? undefined : { consumer: consumerFilter },
        ),
      ])
      grants.value = grantsResponse.items
      requests.value = requestsResponse.items
      navigation.setPendingPermissionRequests(countPendingRequests(requestsResponse.items))
      loadFailed.value = false
    } catch {
      // A previously loaded list stays visible (UX-010); a first load shows
      // the error state with its retry action.
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  async function loadAudit(): Promise<void> {
    auditLoading.value = true
    try {
      const response = await api.queryPermissionsAudit(
        consumerFilter === null ? { limit: 500 } : { principal: consumerFilter, limit: 500 },
      )
      audit.value = response.items
      auditLoadFailed.value = false
    } catch {
      auditLoadFailed.value = true
    } finally {
      auditLoading.value = false
    }
  }

  async function loadCapabilities(): Promise<void> {
    if (capabilities.value.length > 0) return
    try {
      const response = await api.listPermissionCapabilities()
      capabilities.value = response.items
    } catch {
      capabilities.value = []
    }
  }

  // ---- grants tab filtering / search / pagination -------------------------

  const knownConsumers = computed<string[]>(() => [
    ...new Set(grants.value.map((grant) => grant.consumer)),
  ])
  const knownProviders = computed<string[]>(() => [
    ...new Set(grants.value.map((grant) => grant.provider)),
  ])

  const filteredGrants = computed<Grant[]>(() => {
    const term = searchQuery.value.trim().toLowerCase()
    return grants.value.filter((grant) => {
      if (stateFilter.value !== '' && grant.state !== stateFilter.value) return false
      if (
        consumerDropdownFilter.value !== '' &&
        grant.consumer !== consumerDropdownFilter.value
      ) {
        return false
      }
      if (providerFilter.value !== '' && grant.provider !== providerFilter.value) return false
      if (kindFilter.value !== '' && !grant.capability.startsWith(`${kindFilter.value}:`)) {
        return false
      }
      if (term !== '') {
        const haystack = `${grant.consumer} ${grant.capability} ${grant.provider} ${grant.grant_id}`.toLowerCase()
        if (!haystack.includes(term)) return false
      }
      return true
    })
  })

  const pageCount = computed(() =>
    Math.max(1, Math.ceil(filteredGrants.value.length / pageSize.value)),
  )
  const pagedGrants = computed<Grant[]>(() => {
    const clamped = Math.min(pageIndex.value, pageCount.value - 1)
    const start = clamped * pageSize.value
    return filteredGrants.value.slice(start, start + pageSize.value)
  })

  function setPageIndex(next: number): void {
    pageIndex.value = Math.min(Math.max(0, next), pageCount.value - 1)
  }

  // ---- human decisions (Core applies, UI reflects) ------------------------

  function errorMessage(error: unknown): string {
    const code = (error as { code?: string }).code
    if (code === 'PERMISSION_DENIED') return translate('permissions.error.denied')
    if (code === 'VALIDATION_FAILED') return translate('permissions.error.validation')
    if (code === 'NOT_FOUND') return translate('permissions.error.notFound')
    if (code === 'NETWORK') return translate('permissions.error.network')
    return translate('permissions.error.generic')
  }

  async function revokeGrant(grant: Grant): Promise<boolean> {
    try {
      const { grant: updated } = await api.revokeGrant(grant.grant_id)
      grants.value = applyGrantChanged(grants.value, {
        grant_id: updated.grant_id,
        consumer: updated.consumer,
        provider: updated.provider,
        capability: updated.capability,
        state: updated.state,
        action: 'revoked',
      })
      toasts.show({ level: 'success', message: translate('permissions.revoke.success') })
      void loadAudit()
      return true
    } catch (error) {
      // CUI-1703: a Core refusal is an explicit, explainable state — never
      // a raw technical error.
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      return false
    }
  }

  async function createGrant(input: {
    consumer: string
    capability: string
    reason?: string
    scope?: Record<string, unknown>
    dangerous_confirmed?: boolean
  }): Promise<boolean> {
    try {
      const { grant } = await api.createGrant(input)
      grants.value = [...grants.value, grant]
      toasts.show({ level: 'success', message: translate('permissions.grant.success') })
      viewPermissions.invalidate()
      void loadAudit()
      return true
    } catch (error) {
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      return false
    }
  }

  async function decideRequest(
    request: AccessRequest,
    granted: boolean,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<boolean> {
    try {
      const decision = granted
        ? await api.grantAccessRequest(request.request_id, {
            dangerousConfirmed: options?.dangerousConfirmed === true,
          })
        : await api.rejectAccessRequest(request.request_id)
      requests.value = applyRequestDecided(requests.value, {
        request_id: decision.request.request_id,
        consumer: decision.request.consumer,
        capability: decision.request.capability,
        decision: decision.request.state as 'granted' | 'rejected',
        decided_by: decision.request.decided_by ?? '',
        grant_id: decision.grant_id,
      })
      navigation.setPendingPermissionRequests(
        countPendingRequests(requests.value),
      )
      toasts.show({
        level: 'success',
        message: translate(
          granted ? 'permissions.request.grantedToast' : 'permissions.request.rejectedToast',
        ),
      })
      viewPermissions.invalidate()
      void loadAudit()
      return true
    } catch (error) {
      // Idempotence (CUI-804): a refused double decision leaves the request
      // in its current (pending) state — no partial grant is created.
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      return false
    }
  }

  // ---- live events (CUI-304 badge, inline updates, CUI-317) ---------------

  let unsubscribers: Array<() => void> = []

  function onEvent(event: unknown): void {
    const parsed = event as { type?: string; payload?: Record<string, unknown> }
    if (parsed.type === 'grant.changed') {
      const payload = parsed.payload as unknown as Parameters<typeof applyGrantChanged>[1]
      grants.value = applyGrantChanged(grants.value, payload)
      viewPermissions.invalidate()
      void loadAudit()
      return
    }
    if (parsed.type === 'request.created') {
      const payload = parsed.payload as unknown as Parameters<typeof applyRequestCreated>[1]
      requests.value = applyRequestCreated(requests.value, payload)
      navigation.setPendingPermissionRequests(countPendingRequests(requests.value))
      return
    }
    if (parsed.type === 'request.decided') {
      const payload = parsed.payload as unknown as Parameters<typeof applyRequestDecided>[1]
      requests.value = applyRequestDecided(requests.value, payload)
      navigation.setPendingPermissionRequests(countPendingRequests(requests.value))
      viewPermissions.invalidate()
      void loadAudit()
    }
  }

  function start(): void {
    void load()
    if (events === null) return
    unsubscribers.push(events.subscribe(onEvent))
    events.onResumeNeeded(() => {
      // DEC-T13: reconcile by GET after a reconnection — never a replay.
      void load()
      void loadAudit()
    })
  }

  function stop(): void {
    for (const unsubscribe of unsubscribers) unsubscribe()
    unsubscribers = []
  }

  return {
    loading,
    loadFailed,
    grants,
    requests,
    audit,
    capabilities,
    auditLoading,
    auditLoadFailed,
    connectionState,
    pendingCount,
    searchQuery,
    stateFilter,
    kindFilter,
    consumerDropdownFilter,
    providerFilter,
    pageSize,
    pageIndex,
    pageCount,
    knownConsumers,
    knownProviders,
    filteredGrants,
    pagedGrants,
    setPageIndex,
    load,
    loadAudit,
    loadCapabilities,
    revokeGrant,
    createGrant,
    decideRequest,
    start,
    stop,
  }
}

export type PermissionsController = ReturnType<typeof usePermissions>
