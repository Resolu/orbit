/**
 * `/tools` page controller (prompt 06-03, ui 06).
 *
 * Responsibilities:
 * - the three read datasets of the page: the catalogue (CUI-601/602), the
 *   manifest recommendations of 06-01 (CUI-506) and the tool grants (the
 *   same AuthorizationRegistry truth as /permissions, CUI-801) that feed
 *   the reverse « Accès par plugin » view;
 * - the tool detail side panel (CUI-603) with the consumer access union;
 * - the human decisions (grant, revoke) relayed to the Core administration
 *   endpoints — applied and journalised Core-side (PERM-002/007), the UI
 *   only reflects (CUI-1701/806);
 * - live updates from the single WebSocket: `capability.withdrawn` and the
 *   provider lifecycle events mark the matching rows withdrawn (CUI-602 —
 *   never an active ghost), then a coalesced GET reconciliation (DEC-T13)
 *   drops the rows the Core removed;
 * - the **server-checked** dangerous confirmation (CUI-604): the flag only
 *   travels with the request; the refusal without it is Core-side and
 *   journalised (`grant.refused`).
 */
import { computed, ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import {
  EMPTY_TOOL_FILTERS,
  buildPluginToolAccess,
  compareToolItems,
  hasActiveToolFilters,
  markWithdrawn,
  matchesToolFilters,
  type ToolFilters,
} from '@/services/tools'
import type { ToolEvent, ToolEventSource } from '@/services/tools-events'
import type {
  Grant,
  ToolCatalogItem,
  ToolConsumer,
  ToolDetail,
  ToolRecommendationGroup,
} from '@/types/core-api'
import { translate } from '@/i18n'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'

/** Sources consumed by the tools page — the 06-01/05-04 contract. */
export interface ToolsApi {
  listTools(filters?: {
    provider?: string
    risk?: string
    status?: string
    q?: string
  }): Promise<{ items: ToolCatalogItem[]; total: number }>
  getTool(toolRef: string): Promise<ToolDetail>
  listToolRecommendations(filters?: {
    plugin_id?: string
  }): Promise<{ items: ToolRecommendationGroup[]; total: number }>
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
  grantAccessRequest(
    requestId: string,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<{ request: { request_id: string; state: string }; grant_id: string | null }>
  rejectAccessRequest(requestId: string): Promise<unknown>
}

export interface UseToolsOptions {
  api?: ToolsApi
  events?: ToolEventSource | null
}

/** Coalesced GET delay after a withdrawal signal (CUI-602). */
const WITHDRAWN_RECONCILE_DELAY_MS = 1200

export function useTools(options: UseToolsOptions = {}) {
  const api: ToolsApi =
    options.api ?? (new CoreAdminApiClient({ tokenProvider: () => null }) as unknown as ToolsApi)
  const events = options.events === undefined ? null : options.events
  const toasts = useToastStore()
  const viewPermissions = useViewPermissionsStore()

  const loading = ref(true)
  const loadFailed = ref(false)
  const items = ref<ToolCatalogItem[]>([])
  const recommendations = ref<ToolRecommendationGroup[]>([])
  const grants = ref<Grant[]>([])
  const detail = ref<ToolDetail | null>(null)
  const detailLoading = ref(false)
  const detailError = ref<string | null>(null)

  const filters = ref<ToolFilters>({ ...EMPTY_TOOL_FILTERS })

  const filteredItems = computed(() =>
    [...items.value].filter((item) => matchesToolFilters(item, filters.value)).sort(compareToolItems),
  )

  const pluginAccess = computed(() => buildPluginToolAccess(recommendations.value, grants.value))

  const providerOptions = computed(() => {
    const ids = new Set(items.value.map((item) => item.provider.plugin_id))
    return [...ids].sort().map((id) => {
      const name = items.value.find((item) => item.provider.plugin_id === id)?.provider.plugin_name
      return { value: id, label: name ? `${name} (${id})` : id }
    })
  })

  function knownConsumers(): string[] {
    const principals = new Set<string>()
    for (const group of recommendations.value) principals.add(`plugin:${group.plugin_id}`)
    for (const grant of grants.value) principals.add(grant.consumer)
    if (detail.value !== null) {
      for (const consumer of detail.value.consumers) principals.add(consumer.consumer)
    }
    return [...principals].filter((principal) => principal.startsWith('plugin:'))
  }

  async function load(): Promise<void> {
    loading.value = items.value.length === 0
    try {
      const [catalog, suggestions, grantList] = await Promise.all([
        api.listTools(),
        api.listToolRecommendations(),
        api.listGrants(),
      ])
      items.value = catalog.items
      recommendations.value = suggestions.items
      grants.value = grantList.items
      loadFailed.value = false
    } catch {
      // A previously loaded catalogue stays visible (UX-010); a first load
      // shows the error state with its retry action.
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  async function openDetail(toolRef: string): Promise<void> {
    detailLoading.value = true
    detailError.value = null
    try {
      detail.value = await api.getTool(toolRef)
    } catch {
      detailError.value = translate('tools.error.detail')
      detail.value = null
    } finally {
      detailLoading.value = false
    }
  }

  function closeDetail(): void {
    detail.value = null
    detailError.value = null
  }

  async function refreshDetail(): Promise<void> {
    if (detail.value !== null) await openDetail(detail.value.ref)
  }

  // ---- human decisions (Core applies, UI reflects) --------------------------

  function errorMessage(error: unknown): string {
    const typed = error as { code?: string; details?: Record<string, unknown> | null }
    const details = typed.details ?? null
    if (details?.['dangerous_confirmation_required'] === true) {
      return translate('tools.grant.dangerousRefused')
    }
    if (typed.code === 'PERMISSION_DENIED') return translate('permissions.error.denied')
    if (typed.code === 'VALIDATION_FAILED') {
      // A revocation taken on stale state (the grant already changed
      // Core-side) gets its own explicit message (CUI-1703).
      if (details !== null && 'grant_id' in details) {
        return translate('tools.revoke.refused')
      }
      return translate('permissions.error.validation')
    }
    if (typed.code === 'NOT_FOUND') return translate('permissions.error.notFound')
    if (typed.code === 'NETWORK') return translate('permissions.error.network')
    return translate('permissions.error.generic')
  }

  async function grantAccess(input: {
    consumer: string
    tool: Pick<ToolCatalogItem | ToolDetail, 'ref' | 'risk' | 'name'>
    requestId?: string | null
    dangerousConfirmed: boolean
    reason?: string
  }): Promise<boolean> {
    try {
      if (input.requestId !== null && input.requestId !== undefined && input.requestId !== '') {
        // CUI-804: the decision on a pending request uses the dedicated
        // request endpoint (both branches journalised Core-side).
        await api.grantAccessRequest(input.requestId, {
          dangerousConfirmed: input.dangerousConfirmed,
        })
      } else {
        await api.createGrant({
          consumer: input.consumer,
          capability: input.tool.ref,
          reason: input.reason ?? '',
          ...(input.dangerousConfirmed ? { dangerous_confirmed: true } : {}),
        })
      }
      toasts.show({
        level: 'success',
        message: translate('tools.grant.success', { consumer: input.consumer, tool: input.tool.name }),
      })
      viewPermissions.invalidate()
      await Promise.all([load(), refreshDetail()])
      return true
    } catch (error) {
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      // A duplicate 409 means the grant already exists: refresh so the
      // visible state tells the truth (no double grant on retry).
      const code = (error as { code?: string }).code
      if (code === 'VALIDATION_FAILED') await Promise.all([load(), refreshDetail()])
      return false
    }
  }

  async function revokeAccess(input: {
    consumer: string
    tool: Pick<ToolCatalogItem | ToolDetail, 'ref' | 'name'>
    grantId: string | null
  }): Promise<boolean> {
    let grantId = input.grantId
    if (grantId === null) {
      const match = grants.value.find(
        (grant) =>
          grant.capability === input.tool.ref &&
          grant.consumer === input.consumer &&
          grant.state === 'active',
      )
      grantId = match?.grant_id ?? null
    }
    if (grantId === null) {
      toasts.show({ level: 'error', critical: true, message: translate('tools.revoke.missingGrant') })
      return false
    }
    try {
      await api.revokeGrant(grantId)
      toasts.show({
        level: 'success',
        message: translate('tools.revoke.success', { consumer: input.consumer, tool: input.tool.name }),
      })
      viewPermissions.invalidate()
      await Promise.all([load(), refreshDetail()])
      return true
    } catch (error) {
      toasts.show({ level: 'error', critical: true, message: errorMessage(error) })
      return false
    }
  }

  // ---- live events (CUI-602 withdrawal, live access counts) ----------------

  let reconcileTimer: ReturnType<typeof setTimeout> | null = null

  function scheduleReconcile(): void {
    if (reconcileTimer !== null) return
    reconcileTimer = setTimeout(() => {
      reconcileTimer = null
      void load()
      void refreshDetail()
    }, WITHDRAWN_RECONCILE_DELAY_MS)
  }

  function markProviderWithdrawn(pluginId: string, reason: string): void {
    items.value = items.value.map((item) =>
      item.provider.plugin_id === pluginId ? markWithdrawn(item, reason) : item,
    )
  }

  function onEvent(event: ToolEvent): void {
    switch (event.type) {
      case 'capability.withdrawn': {
        // CUI-602: the row renders withdrawn while the deactivation is in
        // progress, then the GET reconciliation drops it — never a ghost.
        items.value = items.value.map((item) =>
          item.ref === event.capabilityRef ? markWithdrawn(item, translate('tools.withdrawn.reason')) : item,
        )
        scheduleReconcile()
        return
      }
      case 'provider.stopping': {
        markProviderWithdrawn(event.pluginId, translate('tools.withdrawn.reason'))
        scheduleReconcile()
        return
      }
      case 'provider.stopped':
      case 'provider.state': {
        markProviderWithdrawn(event.pluginId, translate('tools.withdrawn.reason'))
        scheduleReconcile()
        return
      }
      case 'capability.registered': {
        void load()
        return
      }
      case 'grant.changed': {
        void load()
        if (detail.value !== null && detail.value.ref === event.capability) void refreshDetail()
        return
      }
      case 'request.changed': {
        if (detail.value !== null && detail.value.ref === event.capability) void refreshDetail()
        return
      }
      case 'tool.recommended': {
        void load()
        return
      }
    }
  }

  let unsubscribers: Array<() => void> = []

  function start(): void {
    void load()
    if (events === null) return
    unsubscribers.push(events.subscribe(onEvent))
    events.onResumeNeeded(() => {
      // DEC-T13: reconcile by GET after a reconnection — never a replay.
      void load()
    })
  }

  function stop(): void {
    if (reconcileTimer !== null) {
      clearTimeout(reconcileTimer)
      reconcileTimer = null
    }
    for (const unsubscribe of unsubscribers) unsubscribe()
    unsubscribers = []
  }

  function resetFilters(): void {
    filters.value = { ...EMPTY_TOOL_FILTERS }
  }

  /** Resolve the pending request row of one consumer (decision routing). */
  function pendingRequestOf(consumer: string): string | null {
    const row = detail.value?.consumers.find(
      (entry: ToolConsumer) => entry.consumer === consumer && entry.state === 'request_pending',
    )
    if (row?.request_id) return row.request_id
    return null
  }

  return {
    loading,
    loadFailed,
    items,
    recommendations,
    grants,
    detail,
    detailLoading,
    detailError,
    filters,
    filteredItems,
    pluginAccess,
    providerOptions,
    hasActiveFilters: computed(() => hasActiveToolFilters(filters.value)),
    knownConsumers,
    load,
    openDetail,
    closeDetail,
    refreshDetail,
    grantAccess,
    revokeAccess,
    resetFilters,
    pendingRequestOf,
    start,
    stop,
  }
}

export type ToolsController = ReturnType<typeof useTools>
