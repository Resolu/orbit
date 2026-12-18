/**
 * Dashboard domain projections (prompt 04-05).
 *
 * Pure transforms only: the Dashboard never computes anything that does not
 * come from the 04-04 administration API (`/api/core/plugins`,
 * `/api/core/health`, WebSocket `/api/core/events`) — no business logic and
 * no invented data live here (ARCH-001, VIS-ID-001, METRIC-004).
 */

import type { TranslationKey } from '@/i18n'
import type { IconName } from '@/icons/registry'
import type { FunctionalState } from '@/components/ds/types'
import type { GlobalHealthReport, PluginListResponse, UiEventEnvelope } from '@/types/core-api'

/** Metric-card identifiers; the order is the wireframe order of UI 04 §2. */
export type MetricCardId = 'plugins' | 'tools' | 'capabilities' | 'api' | 'mcp' | 'permissions'

/** Feed categories used by the header event-type filter (FEED-001, UI 04 §3.2). */
export type DashboardEventCategory = 'plugins' | 'health' | 'navigation' | 'core'

/** One clickable metric card (DASH-003, CUI-401). */
export interface MetricCardModel {
  id: MetricCardId
  labelKey: TranslationKey
  /** `null` renders « — » with the unavailable glyph (METRIC-004). */
  value: string | null
  /** Secondary line under the value; `null` when nothing is known. */
  subtext: string | null
  subtextLevel: 'error' | 'muted'
  /** Status dot in the card header; `unknown` for not-yet-delivered sources (AGENT-002). */
  status: FunctionalState
  /** Navigation target (UX-001); every card navigates, even when empty. */
  target: string
  /** True when the card's own source did not respond (EMPTY-007 partial badge). */
  sourceFailed: boolean
}

/** Count-by-state projection used by the Plugins card and the side panel. */
export interface PluginCounts {
  installed: number
  active: number
  failed: number
}

/** One activity-feed entry (FEED-001: source + event + relative timestamp). */
export interface DashboardFeedItem {
  /** Stable DOM key: only newly inserted items animate (FEED-002, ANIM-011). */
  id: string
  seq: number
  /** ISO 8601 UTC of the event (TIME-001); rendered relative (TIME-002). */
  time: string
  category: DashboardEventCategory
  icon: IconName
  sourceLabelKey: TranslationKey
  sourceName: string
  textKey: TranslationKey
  textParams: Record<string, string | number>
  /** CUI-106: clicking an item navigates to the concerned page. */
  link: string | null
}

const PLUGIN_LIFECYCLE_TEXT: Readonly<Record<string, TranslationKey>> = {
  'plugin.*.started': 'dashboard.feed.pluginStarted',
  'plugin.*.stopping': 'dashboard.feed.pluginStopping',
  'plugin.*.stopped': 'dashboard.feed.pluginStopped',
  'plugin.*.process_killed': 'dashboard.feed.pluginKilled',
}

/** Feed category of an event type — mirrors the Core-side whitelist (events_ws.py). */
export function eventCategory(eventType: string): DashboardEventCategory {
  if (eventType === 'ui.navigation.changed') return 'navigation'
  if (eventType.startsWith('core.')) return 'core'
  if (eventType.includes('.health.')) return 'health'
  return 'plugins'
}

/** True when the type is one of the families the Core can deliver. */
export function isKnownEventType(eventType: string): boolean {
  return (
    eventType === 'ui.navigation.changed' ||
    eventType.startsWith('core.') ||
    eventType.startsWith('plugin.')
  )
}

/**
 * Strict mapping of a validated envelope to a feed item. Unknown-but-valid
 * event types are still displayed (never silently dropped); their raw type
 * is technical data rendered as-is (TYPO-001).
 */
export function feedItemFromEnvelope(envelope: UiEventEnvelope): DashboardFeedItem {
  const type = envelope.type
  const category = eventCategory(type)
  const base = {
    id: `${envelope.seq}:${type}`,
    seq: envelope.seq,
    time: envelope.ts,
    category,
  }
  const payload = envelope.payload

  if (type.endsWith('.state.changed')) {
    const pluginId = typeof payload['plugin_id'] === 'string' ? payload['plugin_id'] : '?'
    return {
      ...base,
      icon: 'plugin',
      sourceLabelKey: 'dashboard.source.plugin',
      sourceName: pluginId,
      textKey: 'dashboard.feed.pluginState',
      textParams: {
        plugin: pluginId,
        from: typeof payload['old_state'] === 'string' ? payload['old_state'] : '?',
        to: typeof payload['new_state'] === 'string' ? payload['new_state'] : '?',
      },
      link: pluginId === '?' ? null : `/plugins/${encodeURIComponent(pluginId)}`,
    }
  }

  const lifecycle = PLUGIN_LIFECYCLE_TEXT[type]
  if (lifecycle !== undefined) {
    const pluginId = typeof payload['plugin_id'] === 'string' ? payload['plugin_id'] : '?'
    return {
      ...base,
      icon: 'plugin',
      sourceLabelKey: 'dashboard.source.plugin',
      sourceName: pluginId,
      textKey: lifecycle,
      textParams: { plugin: pluginId },
      link: pluginId === '?' ? null : `/plugins/${encodeURIComponent(pluginId)}`,
    }
  }

  if (type.endsWith('.health.changed')) {
    const pluginId = typeof payload['plugin_id'] === 'string' ? payload['plugin_id'] : '?'
    return {
      ...base,
      icon: 'monitoring',
      sourceLabelKey: 'dashboard.source.plugin',
      sourceName: pluginId,
      textKey: 'dashboard.feed.pluginHealth',
      textParams: {
        plugin: pluginId,
        status: typeof payload['status'] === 'string' ? payload['status'] : '?',
      },
      link: pluginId === '?' ? null : `/plugins/${encodeURIComponent(pluginId)}`,
    }
  }

  if (type === 'ui.navigation.changed') {
    const pluginId = typeof payload['plugin_id'] === 'string' ? payload['plugin_id'] : 'Core'
    const label = typeof payload['label'] === 'string' ? payload['label'] : ''
    const operation = payload['operation'] === 'removed' ? 'removed' : 'added'
    const route =
      typeof payload['route'] === 'string' && payload['route'].startsWith('/')
        ? payload['route']
        : '/plugins'
    return {
      ...base,
      icon: 'pluginView',
      sourceLabelKey: 'dashboard.source.plugin',
      sourceName: pluginId,
      textKey:
        operation === 'removed'
          ? 'dashboard.feed.navigation.removed'
          : 'dashboard.feed.navigation.added',
      textParams: { label },
      link: route,
    }
  }

  if (type === 'core.config.changed' || type === 'core.config.invalid') {
    return {
      ...base,
      icon: 'settings',
      sourceLabelKey: 'dashboard.source.core',
      sourceName: 'Core',
      textKey:
        type === 'core.config.changed'
          ? 'dashboard.feed.coreConfig'
          : 'dashboard.feed.coreConfigInvalid',
      textParams: {},
      link: '/settings',
    }
  }

  return {
    ...base,
    icon: 'activity',
    sourceLabelKey: 'dashboard.source.core',
    sourceName: 'Core',
    textKey: 'dashboard.feed.generic',
    textParams: { type },
    link: null,
  }
}

/**
 * Card projections (DASH-002: max 6). Sources not delivered yet (tools,
 * capabilities, API, MCP, permissions) are `unknown` + « — » — never an
 * error state for an unimplemented feature (AGENT-002, METRIC-004).
 */
export function buildMetricCards(params: {
  plugins: PluginCounts | null
  pluginsSourceOk: boolean | null
}): MetricCardModel[] {
  const pluginsFailed = params.pluginsSourceOk === false
  const pluginsCard: MetricCardModel = params.plugins
    ? {
        id: 'plugins',
        labelKey: 'nav.item.plugins',
        value: `${params.plugins.active}/${params.plugins.installed}`,
        subtext: params.plugins.failed > 0 ? String(params.plugins.failed) : null,
        subtextLevel: 'error',
        status: pluginCardStatus(params.plugins),
        target: '/plugins',
        sourceFailed: pluginsFailed,
      }
    : {
        id: 'plugins',
        labelKey: 'nav.item.plugins',
        value: null,
        subtext: null,
        subtextLevel: 'muted',
        status: 'unknown',
        target: '/plugins',
        sourceFailed: pluginsFailed,
      }

  const unavailable = (
    id: MetricCardId,
    target: string,
    labelKey: TranslationKey,
  ): MetricCardModel => ({
    id,
    labelKey,
    value: null,
    subtext: null,
    subtextLevel: 'muted',
    status: 'unknown',
    target,
    sourceFailed: false,
  })

  return [
    pluginsCard,
    unavailable('tools', '/tools', 'nav.item.tools'),
    unavailable('capabilities', '/capabilities', 'nav.item.capabilities'),
    unavailable('api', '/api', 'nav.item.api'),
    unavailable('mcp', '/mcp', 'nav.item.mcp'),
    unavailable('permissions', '/permissions', 'nav.item.permissions'),
  ]
}

function pluginCardStatus(counts: PluginCounts): FunctionalState {
  if (counts.failed > 0) return 'failed'
  if (counts.active > 0) return 'running'
  return 'idle'
}

/** Exact counts from the health report (`plugins_by_state` is Core-aggregated). */
export function pluginCountsFromHealth(report: GlobalHealthReport): PluginCounts | null {
  const byState = report.plugins_by_state
  if (byState === null || byState === undefined) return null
  return countsFromByState(byState)
}

/** Fallback counts from one plugin-list page (bounded; comment in the caller). */
export function pluginCountsFromList(response: PluginListResponse): PluginCounts | null {
  return countsFromByState(byStateFromListResponse(response))
}

/** Full by-state census rebuilt from one bounded list page (approximate when paginated). */
export function byStateFromListResponse(response: PluginListResponse): Record<string, number> {
  const byState: Record<string, number> = {}
  for (const item of response.items) byState[item.state] = (byState[item.state] ?? 0) + 1
  return byState
}

export function countsFromByState(byState: Record<string, number>): PluginCounts {
  const numberOrNull = (value: unknown): number =>
    typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0
  let registered = 0
  for (const value of Object.values(byState)) registered += numberOrNull(value)
  return {
    // "Installed" = every registered plugin, whatever its persistent state.
    installed: registered,
    active: numberOrNull(byState['active']),
    failed: numberOrNull(byState['failed']),
  }
}

/**
 * Apply one targeted `state.changed` transition to an aggregated count table
 * (CUI-207/DASH-008: targeted update, never a refetch storm).
 */
export function applyStateTransition(
  byState: Record<string, number>,
  oldState: string | null,
  newState: string,
): Record<string, number> {
  const next = { ...byState }
  if (oldState !== null && (next[oldState] ?? 0) > 0) {
    next[oldState] = (next[oldState] ?? 0) - 1
  }
  next[newState] = (next[newState] ?? 0) + 1
  return next
}

/** Canonical functional state for a Core lifecycle status (COLOR-STATE-003). */
export function coreHealthState(status: string): FunctionalState {
  switch (status) {
    case 'running':
      return 'running'
    case 'starting':
      return 'pending'
    case 'stopping':
      return 'paused'
    case 'stopped':
      return 'offline'
    case 'failed':
      return 'failed'
    default:
      return 'unknown'
  }
}
