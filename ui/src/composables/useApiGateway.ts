/**
 * `/api` page controller (prompt 07-03, ui 09, CUI-901..905).
 *
 * Reads only (CUI-905): the discovery inventory of the gateway (07-01),
 * the registry states (CUI-901 route state is **derived**, never stored),
 * the API-domain errors of the Core logs (same source as monitoring,
 * CUI-903) and the named keys of 07-02 (the only writes of the page,
 * confirmed and audited Core-side). The live WebSocket updates the plugin
 * states then reconciles by GET (DEC-T13).
 */
import { computed, ref } from 'vue'

import { translate } from '@/i18n'
import {
  apiErrorsFromLogs,
  buildRouteRows,
  errorCountsBySurface,
  inconsistenciesOf,
  pluginNamesMap,
  pluginStatesMap,
  routeContractFromOpenApi,
  type RouteContract,
} from '@/services/api-gateway'
import type { ApiGatewayEvent, ApiGatewayEventSource } from '@/services/api-gateway-events'
import { CoreAdminApiClient } from '@/services/core-api'
import type {
  ApiErrorRow,
  ApiInconsistency,
  ApiInventoryPlugin,
  ApiInventoryResponse,
  ApiKey,
  ApiKeyCreated,
  ApiKeyListResponse,
  ApiRouteRow,
} from '@/types/api-gateway'
import type {
  Grant,
  GrantListResponse,
  LogListResponse,
  PluginDetail,
  PluginListResponse,
} from '@/types/core-api'

/** Sources consumed by the page — the 07-01/07-02/05-04 contract. */
export interface ApiGatewayApi {
  listPluginApis(): Promise<ApiInventoryResponse>
  listPlugins(options?: { limit?: number; cursor?: string }): Promise<PluginListResponse>
  getPlugin(pluginId: string): Promise<PluginDetail>
  getPluginOpenApi(pluginId: string): Promise<Record<string, unknown>>
  listLogs(filters?: {
    level?: string[]
    source?: string[]
    q?: string
    since?: string
    limit?: number
    order?: 'desc' | 'asc'
  }): Promise<LogListResponse>
  listApiKeys(): Promise<ApiKeyListResponse>
  createApiKey(name: string): Promise<ApiKeyCreated>
  revokeApiKey(keyId: string): Promise<ApiKey>
  listGrants(filters?: { consumer?: string }): Promise<GrantListResponse>
}

export interface UseApiGatewayOptions {
  api?: ApiGatewayApi
  events?: ApiGatewayEventSource | null
}

/** GET reconciliation delay after a live signal (DEC-T13). */
const RECONCILE_DELAY_MS = 800
/** Bounded window of the errors tab / 24 h column. */
const ERROR_WINDOW_MS = 24 * 60 * 60 * 1000
const LOG_LIMIT = 500

export function useApiGateway(options: UseApiGatewayOptions = {}) {
  const api: ApiGatewayApi =
    options.api ??
    (new CoreAdminApiClient({ tokenProvider: () => null }) as unknown as ApiGatewayApi)
  const events = options.events === undefined ? null : options.events

  const loading = ref(true)
  const loadFailed = ref(false)
  const rows = ref<ApiRouteRow[]>([])
  const inventory = ref<ApiInventoryPlugin[]>([])
  const errors = ref<ApiErrorRow[]>([])
  const inconsistencies = ref<ApiInconsistency[]>([])
  const keys = ref<ApiKey[]>([])
  const httpGrants = ref<Grant[]>([])
  const pluginStates = ref<Record<string, string>>({})
  const pluginNames = ref<Record<string, string>>({})

  const errorCodeFilter = ref('')
  const errorPluginFilter = ref('')

  const detailRow = ref<ApiRouteRow | null>(null)
  const detailContract = ref<RouteContract | null>(null)
  const detailLoading = ref(false)
  const detailError = ref<string | null>(null)

  let lastInventory: ApiInventoryPlugin[] = []
  let reconcileTimer: ReturnType<typeof setTimeout> | null = null
  let unsubscribe: (() => void) | null = null

  const filteredErrors = computed(() =>
    errors.value.filter((row) => {
      if (errorCodeFilter.value !== '' && row.code !== errorCodeFilter.value) return false
      if (errorPluginFilter.value !== '' && row.pluginId !== errorPluginFilter.value) return false
      return true
    }),
  )

  const errorCodeOptions = computed(() =>
    [...new Set(errors.value.map((row) => row.code))].sort().map((code) => ({ value: code, label: code })),
  )

  const errorPluginOptions = computed(() =>
    [...new Set(errors.value.map((row) => row.pluginId).filter((id): id is string => id !== null))]
      .sort()
      .map((id) => ({ value: id, label: pluginNames.value[id] ?? id })),
  )

  /** http-client principals and their grants (ui 09 §6). */
  const httpClientPrincipals = computed(() => {
    const principals = new Set<string>()
    for (const key of keys.value) principals.add(key.principal)
    for (const grant of httpGrants.value) principals.add(grant.consumer)
    return [...principals].sort()
  })

  function grantsOf(principal: string): Grant[] {
    return httpGrants.value.filter((grant) => grant.consumer === principal)
  }

  function scheduleReconcile(): void {
    if (reconcileTimer !== null) clearTimeout(reconcileTimer)
    reconcileTimer = setTimeout(() => {
      reconcileTimer = null
      void load()
    }, RECONCILE_DELAY_MS)
  }

  function rebuildRows(errorCounts: Record<string, number>): void {
    rows.value = buildRouteRows({
      inventory: lastInventory,
      pluginStates: pluginStates.value,
      pluginNames: pluginNames.value,
      previous: rows.value,
      errors24h: errorCounts,
    })
  }

  function onEvent(event: ApiGatewayEvent): void {
    if (event.type === 'provider.state') {
      pluginStates.value = { ...pluginStates.value, [event.pluginId]: event.state }
      rebuildRows(errorCountsBySurface(errors.value))
    }
    // Every signal reconciles by GET: the Core stays the single truth.
    scheduleReconcile()
  }

  async function loadPlugins(): Promise<PluginListResponse> {
    const items: PluginListResponse['items'] = []
    let cursor: string | undefined
    for (let page = 0; page < 10; page += 1) {
      const response = await api.listPlugins({ limit: 200, ...(cursor !== undefined ? { cursor } : {}) })
      items.push(...response.items)
      if (response.next_cursor === null) break
      cursor = response.next_cursor
    }
    return { items, total: items.length, next_cursor: null }
  }

  async function loadInconsistencies(plugins: readonly { plugin_id: string; state: string }[]): Promise<void> {
    const candidates = plugins.filter(
      (plugin) => plugin.state === 'failed' || plugin.state === 'installed_invalid' || plugin.state === 'degraded',
    )
    const found: ApiInconsistency[] = []
    for (const candidate of candidates.slice(0, 20)) {
      try {
        const detail = await api.getPlugin(candidate.plugin_id)
        found.push(
          ...inconsistenciesOf({
            plugin_id: detail.plugin_id,
            name: detail.name,
            state: detail.state,
            active_registrations: detail.active_registrations,
            capabilities: (detail.manifest?.capabilities ?? []).map((capability) => ({
              kind: capability.kind,
              name: capability.name,
            })),
          }),
        )
      } catch {
        // A detail that cannot be read is not an inconsistency proof.
      }
    }
    inconsistencies.value = found
  }

  async function load(): Promise<void> {
    loading.value = rows.value.length === 0 && errors.value.length === 0
    try {
      const since = new Date(Date.now() - ERROR_WINDOW_MS).toISOString()
      const [inventoryResponse, plugins, logs, keyList, grants] = await Promise.all([
        api.listPluginApis(),
        loadPlugins(),
        api.listLogs({ since, limit: LOG_LIMIT, order: 'desc' }),
        api.listApiKeys(),
        api.listGrants(),
      ])
      lastInventory = inventoryResponse.plugins
      inventory.value = inventoryResponse.plugins
      pluginStates.value = pluginStatesMap(plugins.items)
      pluginNames.value = pluginNamesMap(plugins.items)
      errors.value = apiErrorsFromLogs(logs.items)
      keys.value = keyList.items
      httpGrants.value = grants.items.filter((grant) => grant.consumer.startsWith('http-client:'))
      rebuildRows(errorCountsBySurface(errors.value))
      await loadInconsistencies(plugins.items)
      loadFailed.value = false
    } catch {
      // A previously loaded view stays visible (UX-010); a first load shows
      // the Error State with its Retry action.
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  async function openDetail(row: ApiRouteRow): Promise<void> {
    detailRow.value = row
    detailContract.value = null
    detailError.value = null
    detailLoading.value = true
    try {
      const document = await api.getPluginOpenApi(row.pluginId)
      detailContract.value = routeContractFromOpenApi(document, row.fullPath, row.method)
    } catch {
      detailError.value = translate('api.detail.contractError')
    } finally {
      detailLoading.value = false
    }
  }

  function closeDetail(): void {
    detailRow.value = null
    detailContract.value = null
    detailError.value = null
  }

  // ---- the only writes of the page: named keys (CUI-905, OQ-05(b)) -------

  async function createKey(name: string): Promise<ApiKeyCreated | null> {
    const created = await api.createApiKey(name)
    // The secret is revealed once by the caller and never retained in the
    // list state (CUI-905/SEC-004): only its metadata is kept.
    const metadata = { ...created } as ApiKey & { secret?: string }
    delete metadata.secret
    keys.value = [metadata, ...keys.value.filter((key) => key.key_id !== created.key_id)]
    return created
  }

  async function revokeKey(keyId: string): Promise<boolean> {
    const updated = await api.revokeApiKey(keyId)
    keys.value = keys.value.map((key) => (key.key_id === updated.key_id ? updated : key))
    return true
  }

  function start(): void {
    if (events !== null) {
      unsubscribe = events.subscribe(onEvent)
      events.onResumeNeeded(scheduleReconcile)
    }
    void load()
  }

  function stop(): void {
    if (reconcileTimer !== null) {
      clearTimeout(reconcileTimer)
      reconcileTimer = null
    }
    if (unsubscribe !== null) {
      unsubscribe()
      unsubscribe = null
    }
  }

  return {
    loading,
    loadFailed,
    rows,
    inventory,
    errors,
    filteredErrors,
    inconsistencies,
    keys,
    httpGrants,
    httpClientPrincipals,
    grantsOf,
    errorCodeFilter,
    errorPluginFilter,
    errorCodeOptions,
    errorPluginOptions,
    detailRow,
    detailContract,
    detailLoading,
    detailError,
    load,
    openDetail,
    closeDetail,
    createKey,
    revokeKey,
    start,
    stop,
  }
}
