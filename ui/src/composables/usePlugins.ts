/**
 * `/plugins` list controller (prompt 04-06, CUI-501..503, CUI-207/208).
 *
 * Responsibilities:
 * - one GET `/api/core/plugins` (limit 200: the UI list is a browsing view,
 *   not an export), rendered through the CUI-501 mapping;
 * - client-side search (300 ms debounce is owned by `DsSearchInput`) and
 *   state/mode filters, persisted per view (LAYOUT-014);
 * - real-time: `plugin.*.state.changed` updates **one** row (CUI-207); an
 *   uninstall removes the row and raises a toast — never a silent hole
 *   (CUI-208); after a reconnection the list is rebuilt by GET (DEC-T13);
 * - a lost WebSocket never clears data (CONN-002).
 */

import { computed, onUnmounted, ref, watch } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import {
  applyFilters,
  applyStateChange,
  isUninstallSignal,
  modesFromRows,
  statesFromRows,
  type PluginListFilters,
  type PluginRowModel,
  rowsFromListResponse,
} from '@/services/plugins-data'
import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import type { PluginListResponse, UiEventEnvelope } from '@/types/core-api'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { translate } from '@/i18n'
import { isActionAvailable, pluginStateView, type PluginActionKind } from '@/services/plugin-states'

/** Sources consumed by the `/plugins` page — the 04-04 contract only. */
export interface PluginsApi {
  listPlugins(options?: { limit?: number; cursor?: string }): Promise<PluginListResponse>
}

/** Seam over the `/api/core/events` WebSocket (same shape as the dashboard). */
export interface PluginsEventsConnection {
  subscribe(handler: (event: UiEventEnvelope) => void): () => void
  onStateChange(handler: (state: 'idle' | 'connecting' | 'open' | 'closed') => void): () => void
  onResumeNeeded?(handler: () => void): void
}

export interface UsePluginsOptions {
  api?: PluginsApi
  events?: PluginsEventsConnection
  preferences?: PreferenceStore
}

export const PLUGINS_LIST_LIMIT = 200

const SEARCH_PREFERENCE_KEY = 'plugins.search'
const STATE_FILTER_PREFERENCE_KEY = 'plugins.stateFilter'
const MODE_FILTER_PREFERENCE_KEY = 'plugins.modeFilter'

export function usePlugins(options: UsePluginsOptions = {}) {
  const preferences = options.preferences ?? new LocalPreferenceStore()
  const api: PluginsApi = options.api ?? new CoreAdminApiClient({ tokenProvider: () => null })
  const events = options.events ?? null
  const navigation = useNavigationStore()
  const toasts = useToastStore()

  // -------------------------------------------------------------- state ---
  const loading = ref(true)
  const refreshing = ref(false)
  const lastRefreshFailed = ref(false)
  const rows = ref<PluginRowModel[]>([])

  const searchTerm = ref(preferences.read(SEARCH_PREFERENCE_KEY, ''))
  const stateFilter = ref(preferences.read(STATE_FILTER_PREFERENCE_KEY, 'all'))
  const modeFilter = ref(preferences.read(MODE_FILTER_PREFERENCE_KEY, 'all'))

  for (const [key, value] of [
    [SEARCH_PREFERENCE_KEY, searchTerm],
    [STATE_FILTER_PREFERENCE_KEY, stateFilter],
    [MODE_FILTER_PREFERENCE_KEY, modeFilter],
  ] as const) {
    watch(value, (next) => preferences.write(key, next))
  }

  const connectionState = ref<'idle' | 'connecting' | 'open' | 'closed'>('idle')

  // ------------------------------------------------------------ fetching ---
  async function load(manual: boolean): Promise<void> {
    if (manual) refreshing.value = true
    try {
      const response = await api.listPlugins({ limit: PLUGINS_LIST_LIMIT })
      rows.value = rowsFromListResponse(response)
      lastRefreshFailed.value = false
    } catch {
      // UX-010: a failed refresh keeps the previously loaded rows.
      lastRefreshFailed.value = true
    } finally {
      loading.value = false
      if (manual) refreshing.value = false
    }
  }

  // --------------------------------------------------------- real time ---
  function onEvent(envelope: UiEventEnvelope): void {
    const uninstallId = isUninstallSignal(envelope)
    if (uninstallId !== null) {
      rows.value = removeLocal(uninstallId)
      toasts.show({
        level: 'info',
        message: translate('plugins.list.removed', { plugin: uninstallId }),
      })
      return
    }
    if (envelope.type.endsWith('.state.changed')) {
      const pluginId = envelope.payload['plugin_id']
      const newState = envelope.payload['new_state']
      if (typeof pluginId === 'string' && typeof newState === 'string') {
        rows.value = applyStateChange(rows.value, pluginId, newState as PluginRowModel['state'])
        if (newState === 'active' || newState === 'disabled') {
          navigation.setPluginState(pluginId, newState)
        }
      }
    }
  }

  function removeLocal(pluginId: string): PluginRowModel[] {
    return rows.value.filter((row) => row.id !== pluginId)
  }

  let unsubscribers: Array<() => void> = []

  // ----------------------------------------------------------- actions ---
  /** One lifecycle action of the ⋯ menu (CUI-503: gated by the state). */
  function isRowActionAvailable(action: PluginActionKind, row: PluginRowModel): boolean {
    return isActionAvailable(action, row.state)
  }

  function rowStateView(row: PluginRowModel) {
    return pluginStateView(row.state)
  }

  // ---------------------------------------------------------- computed ---
  const visibleRows = computed(() =>
    applyFilters(rows.value, {
      search: searchTerm.value,
      state: stateFilter.value,
      mode: modeFilter.value,
    } satisfies PluginListFilters),
  )
  const availableStates = computed(() => statesFromRows(rows.value))
  const availableModes = computed(() => modesFromRows(rows.value))

  function start(): void {
    void load(false)
    if (events === null) return
    unsubscribers.push(events.subscribe(onEvent))
    unsubscribers.push(
      events.onStateChange((state) => {
        connectionState.value = state
      }),
    )
    if (events.onResumeNeeded !== undefined) {
      events.onResumeNeeded(() => {
        void load(false)
      })
    }
  }

  function stop(): void {
    for (const unsubscribe of unsubscribers) unsubscribe()
    unsubscribers = []
  }

  onUnmounted(stop)

  return {
    loading,
    refreshing,
    lastRefreshFailed,
    connectionState,
    rows,
    visibleRows,
    availableStates,
    availableModes,
    searchTerm,
    stateFilter,
    modeFilter,
    start,
    stop,
    refresh: () => load(true),
    isRowActionAvailable,
    rowStateView,
  }
}

export type PluginsController = ReturnType<typeof usePlugins>

// The single WebSocket seam is shared with the Dashboard (one connection
// factory, one connection per page instance).
export { createCoreEventsConnection } from '@/composables/useDashboard'
