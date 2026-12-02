/**
 * Dashboard controller (prompt 04-05): polling + WebSocket + targeted refresh.
 *
 * Responsibilities (CUI-402, DASH-005..008, CUI-207..210):
 * - polling 30 s by default, configurable 5–300 s (or off), persisted per
 *   view (LAYOUT-014, DEC-J03);
 * - manual refresh always available, never blocking, resets the polling
 *   counter (DASH-007);
 * - real-time events from the single WebSocket are the priority source; they
 *   trigger **targeted** updates — the affected card projection and the new
 *   feed item only, never a global animated re-render (DASH-008);
 * - rendering batches of 100 ms (STREAM-002) and, above 10 events/s, the
 *   consecutive `state.changed` events of one plugin are coalesced so the
 *   counters debounce (CUI-210);
 * - a lost WebSocket never clears data (CONN-002); after a reconnection the
 *   state is rebuilt by GET (DEC-T13) and the attempt counter is exposed
 *   (CONN-003);
 * - missing data renders « — » (METRIC-004); a failed refresh keeps the
 *   previously loaded cards (UX-010).
 */

import { computed, onUnmounted, ref } from 'vue'

import { DS_BEHAVIOUR } from '@/components/ds/constants'
import { CoreAdminApiClient } from '@/services/core-api'
import { CoreEventsClient, type CoreEventsConnectionState } from '@/services/core-events'
import {
  applyStateTransition,
  buildMetricCards,
  byStateFromListResponse,
  countsFromByState,
  feedItemFromEnvelope,
  type DashboardFeedItem,
  type MetricCardModel,
} from '@/services/dashboard-data'
import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import type { GlobalHealthReport, PluginListResponse, UiEventEnvelope } from '@/types/core-api'

export const POLLING_MIN_SECONDS = 5
export const POLLING_MAX_SECONDS = 300
export const POLLING_DEFAULT_SECONDS = 30
/** DASH-005: "no view imposes a refresh that cannot be disabled". */
export const POLLING_OFF_SECONDS = 0
/** Bounded in-memory feed (DATA-001 spirit): oldest items are trimmed. */
export const FEED_MAX_ITEMS = 100
/** CUI-210: above this many events per second, counters debounce. */
export const EVENT_BURST_THRESHOLD_PER_SECOND = 10
/** EMPTY-007 partial badge: "N of M sources responded". */
export const DASHBOARD_SOURCE_COUNT = 2

const POLLING_PREFERENCE_KEY = 'dashboard.pollingSeconds'
const FILTER_PREFERENCE_KEY = 'dashboard.eventFilter'
const PERIOD_PREFERENCE_KEY = 'dashboard.eventPeriod'
/** Data older than twice the interval is stale (UI 02 §5, DASH-006). */
const STALE_FACTOR = 2
const EVENT_CATEGORY_VALUES: readonly string[] = ['all', 'plugins', 'health', 'navigation', 'core']

/** Sources consumed by the Dashboard — exactly the 04-04 contract. */
export interface DashboardApi {
  listPlugins(): Promise<PluginListResponse>
  getHealth(): Promise<GlobalHealthReport>
}

/** Seam over the single `/api/core/events` WebSocket (04-04). */
export interface DashboardEventsConnection {
  subscribe(handler: (event: UiEventEnvelope) => void): () => void
  onStateChange(handler: (state: CoreEventsConnectionState) => void): () => void
  /**
   * Reconciliation hook (DEC-T13): invoked after every reconnection; the
   * consumer rebuilds its state by GET, the server never replays history.
   */
  onResumeNeeded?(handler: () => void): void
}

/** Event-period filter of the view header (UI 04 §2, DASH-001). */
export type EventPeriod = 'all' | '900' | '3600' | '86400'

export const EVENT_PERIODS: readonly { value: EventPeriod; labelKey: string }[] = [
  { value: 'all', labelKey: 'dashboard.filter.period.all' },
  { value: '900', labelKey: 'dashboard.filter.period.15m' },
  { value: '3600', labelKey: 'dashboard.filter.period.1h' },
  { value: '86400', labelKey: 'dashboard.filter.period.24h' },
]

export const EVENT_CATEGORY_FILTERS: readonly { value: string; labelKey: string }[] = [
  { value: 'all', labelKey: 'dashboard.filter.type.all' },
  { value: 'plugins', labelKey: 'dashboard.filter.type.plugins' },
  { value: 'health', labelKey: 'dashboard.filter.type.health' },
  { value: 'navigation', labelKey: 'dashboard.filter.type.navigation' },
  { value: 'core', labelKey: 'dashboard.filter.type.core' },
]

export interface UseDashboardOptions {
  api?: DashboardApi
  events?: DashboardEventsConnection
  preferences?: PreferenceStore
  /** Override for tests; defaults to `Date.now()`. */
  now?: () => number
}

/** Production wiring of the events seam over the 04-04 WebSocket client. */
export function createCoreEventsConnection(
  url = '/api/core/events',
): DashboardEventsConnection & { client: CoreEventsClient } {
  const subscribers = new Set<(event: UiEventEnvelope) => void>()
  const stateSubscribers = new Set<(state: CoreEventsConnectionState) => void>()
  const resumeSubscribers = new Set<() => void>()
  const client = new CoreEventsClient({
    url: absoluteWebSocketUrl(url),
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

function absoluteWebSocketUrl(url: string): string {
  if (url.startsWith('ws://') || url.startsWith('wss://')) return url
  if (typeof window === 'undefined' || window.location === undefined) return url
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${url}`
}

function clampPolling(seconds: number): number {
  if (!Number.isFinite(seconds)) return POLLING_DEFAULT_SECONDS
  if (seconds === POLLING_OFF_SECONDS) return POLLING_OFF_SECONDS
  return Math.min(POLLING_MAX_SECONDS, Math.max(POLLING_MIN_SECONDS, Math.round(seconds)))
}

export function useDashboard(options: UseDashboardOptions = {}) {
  const now = options.now ?? Date.now
  const preferences = options.preferences ?? new LocalPreferenceStore()
  const api: DashboardApi = options.api ?? new CoreAdminApiClient({ tokenProvider: () => null })
  const events = options.events ?? null

  // -------------------------------------------------------------- state ---
  const loading = ref(true)
  const refreshing = ref(false)
  const feed = ref<DashboardFeedItem[]>([])
  /** Ids of the items inserted by the latest batch (FEED-002 animation). */
  const enteringIds = ref<ReadonlySet<string>>(new Set())
  /** Exact census served by `GET /api/core/health` (`plugins_by_state`). */
  const pluginsByState = ref<Record<string, number> | null>(null)
  const health = ref<GlobalHealthReport | null>(null)
  const pluginsSourceOk = ref<boolean | null>(null)
  const healthSourceOk = ref<boolean | null>(null)
  const lastUpdatedAt = ref<number | null>(null)
  const lastRefreshFailed = ref(false)
  const connectionState = ref<CoreEventsConnectionState>('idle')
  const reconnectAttempts = ref(0)
  const nowTick = ref(now())

  const pollingSeconds = ref(
    clampPolling(preferences.read(POLLING_PREFERENCE_KEY, POLLING_DEFAULT_SECONDS)),
  )
  const storedFilter = preferences.read<string>(FILTER_PREFERENCE_KEY, 'all')
  const eventCategoryFilter = ref<string>(
    EVENT_CATEGORY_VALUES.includes(storedFilter) ? storedFilter : 'all',
  )
  const storedPeriod = preferences.read<string>(PERIOD_PREFERENCE_KEY, 'all')
  const eventPeriod = ref<EventPeriod>(
    EVENT_PERIODS.some((period) => period.value === storedPeriod)
      ? (storedPeriod as EventPeriod)
      : 'all',
  )

  // --------------------------------------------------- projections (pure) ---
  /**
   * Last-known-good census: a failed refresh never clears it (UX-010);
   * `pluginsSourceOk` only drives the partial badge (EMPTY-007).
   */
  const pluginCounts = computed(() => {
    if (pluginsByState.value === null) return null
    return countsFromByState(pluginsByState.value)
  })

  /**
   * Metric cards are a pure projection of the census (DASH-003): a targeted
   * census update re-renders the affected value only — never the page.
   */
  const cards = computed<MetricCardModel[]>(() =>
    buildMetricCards({ plugins: pluginCounts.value, pluginsSourceOk: pluginsSourceOk.value }),
  )

  const partial = computed(() => {
    const oks = [pluginsSourceOk.value, healthSourceOk.value]
    const responded = oks.filter((value) => value === true).length
    const failed = oks.filter((value) => value === false).length
    return {
      responded,
      failed,
      total: DASHBOARD_SOURCE_COUNT,
      isPartial: failed > 0 && responded > 0,
    }
  })

  /** DASH-006 / UI 02 §5: stale data or a failed refresh turns the indicator. */
  const stale = computed(() => {
    if (lastRefreshFailed.value) return true
    if (lastUpdatedAt.value === null || pollingSeconds.value === POLLING_OFF_SECONDS) return false
    return nowTick.value - lastUpdatedAt.value > STALE_FACTOR * pollingSeconds.value * 1000
  })

  /** Empty ecosystem (CUI-001): zero registered plugins. */
  const zeroPlugins = computed(() => pluginCounts.value?.installed === 0)

  const filteredFeed = computed<DashboardFeedItem[]>(() => {
    const category = eventCategoryFilter.value
    const periodSeconds = eventPeriod.value === 'all' ? 0 : Number(eventPeriod.value)
    const cutoff = periodSeconds > 0 ? nowTick.value - periodSeconds * 1000 : 0
    return feed.value.filter((item) => {
      if (category !== 'all' && item.category !== category) return false
      return cutoff <= 0 || Date.parse(item.time) >= cutoff
    })
  })

  // ------------------------------------------------------ refresh (GET) ---
  async function refresh(): Promise<void> {
    if (refreshing.value) return // DASH-007: no request spam, never blocking.
    refreshing.value = true
    const [pluginsResult, healthResult] = await Promise.allSettled([
      api.listPlugins(),
      api.getHealth(),
    ])
    if (healthResult.status === 'fulfilled') {
      healthSourceOk.value = true
      health.value = healthResult.value
      // `plugins_by_state` is the exact Core-aggregated census.
      if (healthResult.value.plugins_by_state !== null) {
        pluginsByState.value = { ...healthResult.value.plugins_by_state }
      }
    } else {
      healthSourceOk.value = false
    }
    if (pluginsResult.status === 'fulfilled') {
      pluginsSourceOk.value = true
      // Fallback census from one bounded list page when health had no census.
      if (pluginsByState.value === null) {
        pluginsByState.value = byStateFromListResponse(pluginsResult.value)
      }
    } else {
      pluginsSourceOk.value = false
    }
    loading.value = false
    refreshing.value = false
    if (pluginsSourceOk.value === false && healthSourceOk.value === false) {
      lastRefreshFailed.value = true // DASH-006: "Update failed" warning.
    } else {
      lastRefreshFailed.value = false
      lastUpdatedAt.value = now()
    }
  }

  // --------------------------------------------------- polling (DASH-005) ---
  let pollingTimer: ReturnType<typeof setTimeout> | null = null

  function armPolling(): void {
    if (pollingTimer !== null) clearTimeout(pollingTimer)
    pollingTimer = null
    if (pollingSeconds.value === POLLING_OFF_SECONDS) return
    pollingTimer = setTimeout(() => {
      pollingTimer = null
      void refresh().then(() => armPolling())
    }, pollingSeconds.value * 1000)
  }

  function setPolling(seconds: number): void {
    pollingSeconds.value = clampPolling(seconds)
    preferences.write(POLLING_PREFERENCE_KEY, pollingSeconds.value)
    armPolling() // Changing the setting resets the counter (DASH-007).
  }

  async function refreshManually(): Promise<void> {
    await refresh()
    armPolling() // A manual refresh resets the polling counter (DASH-007).
  }

  function setEventCategoryFilter(value: string): void {
    eventCategoryFilter.value = value
    preferences.write(FILTER_PREFERENCE_KEY, value)
  }

  function setEventPeriod(value: EventPeriod): void {
    eventPeriod.value = value
    preferences.write(PERIOD_PREFERENCE_KEY, value)
  }

  // -------------------------------------------- WebSocket (CUI-207/210) ---
  const eventBuffer: UiEventEnvelope[] = []
  let flushTimer: ReturnType<typeof setTimeout> | null = null
  /** Arrival timestamps inside the trailing 1 s window (CUI-210). */
  const recentArrivals: number[] = []

  function onEvent(envelope: UiEventEnvelope): void {
    const timestamp = now()
    recentArrivals.push(timestamp)
    while (recentArrivals.length > 0 && timestamp - (recentArrivals[0] ?? 0) > 1000) {
      recentArrivals.shift()
    }
    eventBuffer.push(envelope)
    if (flushTimer !== null) return
    flushTimer = setTimeout(() => {
      flushTimer = null
      flushEvents()
    }, DS_BEHAVIOUR.streamBatchMs)
  }

  function flushEvents(): void {
    if (eventBuffer.length === 0) return
    let batch = eventBuffer.splice(0, eventBuffer.length)
    // CUI-210: under a burst (>10 events/s), consecutive `state.changed`
    // events of one plugin are coalesced — only the latest reaches the UI.
    if (recentArrivals.length > EVENT_BURST_THRESHOLD_PER_SECOND) {
      batch = coalesceStateChanges(batch)
    }
    applyEventBatch(batch)
  }

  function applyEventBatch(batch: readonly UiEventEnvelope[]): void {
    const items: DashboardFeedItem[] = []
    for (const envelope of batch) {
      items.push(feedItemFromEnvelope(envelope))
      applyTargetedCensusUpdate(envelope)
    }
    const newestFirst = items.reverse()
    feed.value = [...newestFirst, ...feed.value].slice(0, FEED_MAX_ITEMS)
    enteringIds.value = new Set(newestFirst.map((item) => item.id))
    scheduleEnteringCleanup()
  }

  /**
   * Targeted update of the Plugins projection from one event (DASH-008):
   * only the census changes; the cards `computed` re-renders the affected
   * value — no refetch, no global re-render.
   */
  function applyTargetedCensusUpdate(envelope: UiEventEnvelope): void {
    if (!envelope.type.endsWith('.state.changed')) return
    if (pluginsByState.value === null) return
    const newState = envelope.payload['new_state']
    if (typeof newState !== 'string') return
    const oldState =
      typeof envelope.payload['old_state'] === 'string' ? envelope.payload['old_state'] : null
    pluginsByState.value = applyStateTransition(pluginsByState.value, oldState, newState)
  }

  let enteringCleanupTimer: ReturnType<typeof setTimeout> | null = null
  function scheduleEnteringCleanup(): void {
    if (enteringCleanupTimer !== null) clearTimeout(enteringCleanupTimer)
    enteringCleanupTimer = setTimeout(() => {
      enteringCleanupTimer = null
      enteringIds.value = new Set()
    }, 400) // One cleanup per batch, above animation-duration-base (200 ms).
  }

  function onConnectionState(state: CoreEventsConnectionState): void {
    connectionState.value = state
    if (state === 'open') {
      reconnectAttempts.value = 0
    } else if (state === 'connecting' && reconnectAttempts.value < 99) {
      reconnectAttempts.value += 1 // CONN-003: visible attempt counter.
    }
  }

  // ----------------------------------------------------- clock (TIME-002) ---
  let tickTimer: ReturnType<typeof setInterval> | null = null
  function startClock(): void {
    if (tickTimer !== null) return
    tickTimer = setInterval(() => {
      nowTick.value = now()
    }, 1000)
  }

  // ------------------------------------------------------------ lifecycle ---
  let unsubscribeEvents: (() => void) | null = null
  let unsubscribeState: (() => void) | null = null
  let started = false

  function start(): void {
    if (started) return
    started = true
    startClock()
    void refresh().then(() => armPolling())
    if (events !== null) {
      unsubscribeEvents = events.subscribe(onEvent)
      unsubscribeState = events.onStateChange(onConnectionState)
      events.onResumeNeeded?.(() => {
        // DEC-T13: reconciliation by GET, never an event replay.
        pluginsByState.value = null
        void refresh()
      })
    }
  }

  function stop(): void {
    started = false
    if (pollingTimer !== null) clearTimeout(pollingTimer)
    pollingTimer = null
    if (flushTimer !== null) clearTimeout(flushTimer)
    flushTimer = null
    if (enteringCleanupTimer !== null) clearTimeout(enteringCleanupTimer)
    enteringCleanupTimer = null
    if (tickTimer !== null) clearInterval(tickTimer)
    tickTimer = null
    unsubscribeEvents?.()
    unsubscribeEvents = null
    unsubscribeState?.()
    unsubscribeState = null
  }

  onUnmounted(stop)

  return {
    // state
    loading,
    refreshing,
    cards,
    feed,
    filteredFeed,
    enteringIds,
    health,
    pluginCounts,
    pluginsByState,
    pluginsSourceOk,
    healthSourceOk,
    partial,
    stale,
    zeroPlugins,
    lastUpdatedAt,
    lastRefreshFailed,
    connectionState,
    reconnectAttempts,
    nowTick,
    pollingSeconds,
    eventCategoryFilter,
    eventPeriod,
    // actions
    start,
    stop,
    refresh,
    refreshManually,
    setPolling,
    setEventCategoryFilter,
    setEventPeriod,
  }
}

export type DashboardController = ReturnType<typeof useDashboard>

function coalesceStateChanges(batch: readonly UiEventEnvelope[]): UiEventEnvelope[] {
  const result: UiEventEnvelope[] = []
  const lastIndexByPlugin = new Map<string, number>()
  for (const envelope of batch) {
    if (!envelope.type.endsWith('.state.changed')) {
      result.push(envelope)
      continue
    }
    const pluginId =
      typeof envelope.payload['plugin_id'] === 'string' ? envelope.payload['plugin_id'] : ''
    const existingIndex = lastIndexByPlugin.get(pluginId)
    if (existingIndex !== undefined) {
      result[existingIndex] = envelope // keep only the latest state
    } else {
      result.push(envelope)
      lastIndexByPlugin.set(pluginId, result.length - 1)
    }
  }
  return result
}
