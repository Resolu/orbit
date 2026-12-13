/**
 * Monitoring controller (prompt 10-02, UI 11).
 *
 * Consumes the 10-01 administration reads and the `plugin.<id>.health.changed`
 * events of the 04-04 WebSocket:
 * - real-time incidents and health changes (CUI-1103) with **targeted**
 *   updates (DASH-008: only the affected line/count changes);
 * - a lost stream keeps every loaded datum, marks it stale (CUI-1104,
 *   CONN-002) and reconciles by GET after reconnection (DEC-T13);
 * - missing measurements stay missing (« — », METRIC-004/MON-005);
 * - per-zone failures are independent: one failed source never empties the
 *   others (ERR-004 retry per zone, UX-010).
 */

import { computed, onUnmounted, ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import type { CoreEventsConnectionState } from '@/services/core-events'
import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import {
  aggregateHealth,
  applyHealthEvent,
  buildMonitoringMetrics,
  filterIncidents,
  incidentPlugins,
  incidentView,
  type IncidentFilters,
  type IncidentPeriodFilter,
  type IncidentSeverityFilter,
} from '@/services/monitoring'
import {
  createCoreMonitoringEvents,
  isHealthEvent,
  parseHealthChanged,
  type MonitoringEventsConnection,
} from '@/services/monitoring-events'
import type {
  ActionAccepted,
  GlobalHealthReport,
  HealthIncident,
  HealthIncidentList,
  PluginHealthOverview,
  PluginHealthOverviewList,
  UiEventEnvelope,
} from '@/types/core-api'

/** Sources consumed by the page: exactly the 10-01 reads (+ activate). */
export interface MonitoringApi {
  getHealth(): Promise<GlobalHealthReport>
  listHealthIncidents(filters?: {
    pluginId?: string
    severity?: string
    since?: string
    limit?: number
  }): Promise<HealthIncidentList>
  listHealthPlugins(): Promise<PluginHealthOverviewList>
  activate(pluginId: string): Promise<ActionAccepted>
}

export interface UseMonitoringOptions {
  api?: MonitoringApi
  events?: MonitoringEventsConnection
  /** Persists the filters across navigation (LAYOUT-014, V-14). */
  preferences?: PreferenceStore
  /** Override for tests; defaults to `Date.now()`. */
  now?: () => number
}

const FILTERS_PREFERENCE_KEY = 'monitoring.filters'

const DEFAULT_FILTERS: IncidentFilters = {
  severity: 'all',
  plugin: 'all',
  period: 'all',
  search: '',
}

function restoreFilters(preferences: PreferenceStore): IncidentFilters {
  const stored = preferences.read<Partial<IncidentFilters>>(FILTERS_PREFERENCE_KEY, {})
  return { ...DEFAULT_FILTERS, ...stored }
}

/** Bounded incident page (DATA-001 spirit: the store is bounded too). */
export const INCIDENT_PAGE_LIMIT = 500
/** Duration of the enter animation marking (ANIM-011, FEED-002). */
const ENTERING_CLEANUP_MS = 400
/** Targeted refetch coalescing after a health event (STREAM-002). */
const EVENT_DEBOUNCE_MS = 100
/** Delay between the accepted activation and the reconciliation read. */
const REACTIVATE_RECONCILE_MS = 800

export function useMonitoring(options: UseMonitoringOptions = {}) {
  const now = options.now ?? Date.now
  const api: MonitoringApi = options.api ?? new CoreAdminApiClient({ tokenProvider: () => null })
  const events = options.events ?? null
  const preferences = options.preferences ?? new LocalPreferenceStore()

  // ---------------------------------------------------------------- state ---
  const health = ref<GlobalHealthReport | null>(null)
  const incidents = ref<HealthIncident[]>([])
  const incidentTotal = ref(0)
  const plugins = ref<PluginHealthOverview[]>([])
  const limits = ref<HealthIncidentList['limits']>(null)

  const healthLoading = ref(true)
  const incidentsLoading = ref(true)
  const pluginsLoading = ref(true)
  const healthError = ref(false)
  const incidentsError = ref(false)
  const pluginsError = ref(false)
  const refreshing = ref(false)
  const lastUpdatedAt = ref<number | null>(null)
  const nowTick = ref(now())

  const connectionState = ref<CoreEventsConnectionState>('idle')
  const reconnectAttempts = ref(0)
  /** The stream was genuinely open once: only then can it be "lost". */
  const streamWasOpen = ref(false)
  /** Ids inserted by the latest event-driven refresh (only they animate). */
  const enteringIncidentIds = ref<ReadonlySet<string>>(new Set())

  const filters = ref<IncidentFilters>(restoreFilters(preferences))
  const selectedIncidentId = ref<string | null>(null)

  const reactivating = ref<string | null>(null)
  const reactivateError = ref<string | null>(null)

  // ------------------------------------------------------- projections ---
  const metrics = computed(() =>
    buildMonitoringMetrics({
      health: health.value,
      plugins: plugins.value,
      incidents: incidents.value,
      now: nowTick.value,
    }),
  )

  const aggregate = computed(() => aggregateHealth(health.value, plugins.value))

  const filteredIncidents = computed(() =>
    filterIncidents(incidents.value, filters.value, nowTick.value),
  )

  const incidentViews = computed(() =>
    filteredIncidents.value.map((incident) => incidentView(incident, nowTick.value)),
  )

  const pluginFilterOptions = computed(() => incidentPlugins(incidents.value))

  const selectedIncident = computed(
    () => incidentViews.value.find((item) => item.id === selectedIncidentId.value) ?? null,
  )

  /** CUI-1104: the stream is lost while data is already displayed. */
  const streamLost = computed(
    () =>
      events !== null &&
      streamWasOpen.value &&
      lastUpdatedAt.value !== null &&
      connectionState.value !== 'open',
  )

  const stale = computed(() => streamLost.value)

  const partial = computed(() => {
    const failed = [healthError.value, incidentsError.value, pluginsError.value].filter(Boolean)
    return failed.length > 0 && failed.length < 3
  })

  // ----------------------------------------------------------- refresh ---
  async function refreshHealth(): Promise<void> {
    try {
      health.value = await api.getHealth()
      healthError.value = false
    } catch {
      healthError.value = true // Last-known-good kept (UX-010).
    } finally {
      healthLoading.value = false
    }
  }

  async function refreshIncidents(markNew = false): Promise<void> {
    const previous = new Set(incidents.value.map((incident) => incident.incident_id))
    try {
      const page = await api.listHealthIncidents({ limit: INCIDENT_PAGE_LIMIT })
      incidents.value = page.items
      incidentTotal.value = page.total
      limits.value = page.limits
      incidentsError.value = false
      if (markNew) {
        const fresh = page.items
          .map((incident) => incident.incident_id)
          .filter((id) => !previous.has(id))
        if (fresh.length > 0) markEntering(new Set(fresh))
      }
    } catch {
      incidentsError.value = true
    } finally {
      incidentsLoading.value = false
    }
  }

  async function refreshPlugins(): Promise<void> {
    try {
      const page = await api.listHealthPlugins()
      plugins.value = page.items
      if (page.limits !== null) limits.value = page.limits
      pluginsError.value = false
    } catch {
      pluginsError.value = true
    } finally {
      pluginsLoading.value = false
    }
  }

  async function refreshAll(): Promise<void> {
    if (refreshing.value) return
    refreshing.value = true
    await Promise.allSettled([refreshHealth(), refreshIncidents(), refreshPlugins()])
    refreshing.value = false
    lastUpdatedAt.value = now()
  }

  // ------------------------------------------------ real-time (CUI-1103) ---
  let debounceTimer: ReturnType<typeof setTimeout> | null = null
  let enteringTimer: ReturnType<typeof setTimeout> | null = null
  let pendingNew = false

  function markEntering(ids: ReadonlySet<string>): void {
    enteringIncidentIds.value = ids
    if (enteringTimer !== null) clearTimeout(enteringTimer)
    enteringTimer = setTimeout(() => {
      enteringTimer = null
      enteringIncidentIds.value = new Set()
    }, ENTERING_CLEANUP_MS)
  }

  function scheduleTargetedRefresh(markNew: boolean): void {
    pendingNew = pendingNew || markNew
    if (debounceTimer !== null) return
    debounceTimer = setTimeout(() => {
      debounceTimer = null
      const withNew = pendingNew
      pendingNew = false
      void refreshIncidents(withNew)
      void refreshHealth()
    }, EVENT_DEBOUNCE_MS)
  }

  function onEvent(envelope: UiEventEnvelope): void {
    if (isHealthEvent(envelope.type)) {
      const payload = parseHealthChanged(envelope.payload)
      if (payload === null) return
      // Targeted line update: no refetch, no global re-render (DASH-008).
      plugins.value = applyHealthEvent(plugins.value, envelope.payload)
      scheduleTargetedRefresh(true)
      return
    }
    // A lifecycle change (activation after Re-activate, restart…) affects
    // the plugin line and the incident history: reconcile those two zones.
    if (envelope.type.startsWith('plugin.') && envelope.type.endsWith('.state.changed')) {
      scheduleTargetedRefresh(false)
    }
  }

  function onConnectionState(state: CoreEventsConnectionState): void {
    connectionState.value = state
    if (state === 'open') {
      reconnectAttempts.value = 0
      streamWasOpen.value = true
    } else if (state === 'connecting' && reconnectAttempts.value < 99) {
      reconnectAttempts.value += 1
    }
  }

  // ---------------------------------------------------- reactivation ---
  async function reactivate(pluginId: string): Promise<boolean> {
    reactivating.value = pluginId
    reactivateError.value = null
    try {
      await api.activate(pluginId)
      setTimeout(() => {
        void refreshPlugins()
        void refreshIncidents()
      }, REACTIVATE_RECONCILE_MS)
      return true
    } catch {
      reactivateError.value = pluginId
      return false
    } finally {
      reactivating.value = null
    }
  }

  // ------------------------------------------------------------ filters ---
  function updateFilters(patch: Partial<IncidentFilters>): void {
    filters.value = { ...filters.value, ...patch }
    preferences.write(FILTERS_PREFERENCE_KEY, filters.value)
  }
  function setSeverity(value: IncidentSeverityFilter): void {
    updateFilters({ severity: value })
  }
  function setPlugin(value: string): void {
    updateFilters({ plugin: value })
  }
  function setPeriod(value: IncidentPeriodFilter): void {
    updateFilters({ period: value })
  }
  function setSearch(value: string): void {
    updateFilters({ search: value })
  }
  function toggleIncident(id: string): void {
    selectedIncidentId.value = selectedIncidentId.value === id ? null : id
  }

  // ---------------------------------------------------------- lifecycle ---
  let tickTimer: ReturnType<typeof setInterval> | null = null
  let unsubscribeEvents: (() => void) | null = null
  let unsubscribeState: (() => void) | null = null
  let started = false

  function start(): void {
    if (started) return
    started = true
    tickTimer = setInterval(() => {
      nowTick.value = now()
    }, 1000)
    void refreshAll()
    if (events !== null) {
      unsubscribeEvents = events.subscribe(onEvent)
      unsubscribeState = events.onStateChange(onConnectionState)
      events.onResumeNeeded?.(() => {
        // DEC-T13: reconciliation by GET, never an event replay.
        void refreshAll()
      })
    }
  }

  function stop(): void {
    started = false
    if (tickTimer !== null) clearInterval(tickTimer)
    tickTimer = null
    if (debounceTimer !== null) clearTimeout(debounceTimer)
    debounceTimer = null
    if (enteringTimer !== null) clearTimeout(enteringTimer)
    enteringTimer = null
    unsubscribeEvents?.()
    unsubscribeEvents = null
    unsubscribeState?.()
    unsubscribeState = null
  }

  onUnmounted(stop)

  return {
    // data
    health,
    incidents,
    incidentTotal,
    plugins,
    limits,
    metrics,
    aggregate,
    filteredIncidents,
    incidentViews,
    pluginFilterOptions,
    selectedIncident,
    selectedIncidentId,
    // states
    healthLoading,
    incidentsLoading,
    pluginsLoading,
    healthError,
    incidentsError,
    pluginsError,
    refreshing,
    partial,
    stale,
    streamLost,
    lastUpdatedAt,
    nowTick,
    connectionState,
    reconnectAttempts,
    enteringIncidentIds,
    filters,
    reactivating,
    reactivateError,
    // actions
    start,
    stop,
    refreshAll,
    refreshHealth,
    refreshIncidents,
    refreshPlugins,
    reactivate,
    setSeverity,
    setPlugin,
    setPeriod,
    setSearch,
    toggleIncident,
  }
}

export type MonitoringController = ReturnType<typeof useMonitoring>

/**
 * Production events connection, opened and guarded: a host without
 * WebSocket support (tests, sandboxed webviews) simply returns `null` and
 * the page keeps its GET reads.
 */
export function createMonitoringEventsSafely(): MonitoringEventsConnection | null {
  try {
    const connection = createCoreMonitoringEvents()
    connection.client.connect()
    return connection
  } catch {
    return null
  }
}
