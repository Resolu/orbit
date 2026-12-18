/**
 * Monitoring domain projections (prompt 10-02, UI 11).
 *
 * Pure transforms only: the page never invents health data. Everything
 * displayed comes from the 10-01 administration reads
 * (`/api/core/health`, `/api/core/health/incidents`,
 * `/api/core/health/plugins`) or from `plugin.<id>.health.changed` events
 * (CUI-1103). Missing measurements stay missing (« — », METRIC-004/MON-005),
 * and every state is one of the nine canonical ones (COLOR-STATE-001/003).
 */

import type { FunctionalState } from '@/components/ds/types'
import type { TranslationKey } from '@/i18n'
import { pluginStateView } from '@/services/plugin-states'
import type {
  GlobalHealthReport,
  HealthIncident,
  PluginHealthOverview,
  PluginState,
} from '@/types/core-api'

/** Health level vocabulary of the HealthMonitor (arch. 16 §3). */
export type HealthLevel = 'healthy' | 'degraded' | 'failed'

/** The six metric cards of UI 11 §2 (DASH-002: at most six). */
export type MonitoringMetricId =
  | 'overall'
  | 'pluginsError'
  | 'incidents24h'
  | 'restarts24h'
  | 'latencyP95'
  | 'mcpErrors'

/** One pure-display metric card with its navigation target (CUI-104). */
export interface MonitoringMetric {
  id: MonitoringMetricId
  labelKey: TranslationKey
  /** `null` renders « — » (METRIC-004). */
  value: string | null
  status: FunctionalState
  target: string
  /** Explicit reason of a `null` value, shown as a tooltip. */
  missingTooltipKey: TranslationKey | null
}

/** Severity filter values of the view header (UI 11 §3.2, DATA-003). */
export type IncidentSeverityFilter = 'all' | 'degraded' | 'failed' | 'restart' | 'auto-disable'

/** Period filter values (seconds as strings, `all` for no bound). */
export type IncidentPeriodFilter = 'all' | '900' | '3600' | '86400' | '604800'

export interface IncidentFilters {
  severity: IncidentSeverityFilter
  plugin: string
  period: IncidentPeriodFilter
  search: string
}

/** One incident row, fully projected for rendering. */
export interface IncidentView {
  id: string
  timestamp: string
  relativeTime: string
  absoluteTime: string
  source: string
  sourceIsCore: boolean
  pluginLink: string | null
  kind: string
  kindLabelKey: TranslationKey
  severityState: FunctionalState
  severityLabelKey: TranslationKey
  action: string | null
  actionLabelKey: TranslationKey
  result: string | null
  invocationId: string | null
  /** Summarised, sanitised cause (ERR-002). */
  cause: string
  /** True for an automatic disable: the recovery actions are exposed (CUI-1102). */
  autoDisabled: boolean
  detailRows: { labelKey: TranslationKey; value: string }[]
}

/** Aggregate of the global health for the header and overall card (CUI-202). */
export interface HealthAggregate {
  state: FunctionalState
  level: HealthLevel
  healthy: number
  degraded: number
  failed: number
  total: number
}

const KIND_LABELS: Record<string, TranslationKey> = {
  handler_exception: 'monitoring.kind.handlerException',
  handler_timeout: 'monitoring.kind.handlerTimeout',
  heartbeat_missing: 'monitoring.kind.heartbeatMissing',
  health_check_error: 'monitoring.kind.healthCheckError',
  health_check_timeout: 'monitoring.kind.healthCheckTimeout',
  loop_lag: 'monitoring.kind.loopLag',
  process_killed: 'monitoring.kind.processKilled',
  declared_degraded: 'monitoring.kind.declaredDegraded',
  declared_unhealthy: 'monitoring.kind.declaredUnhealthy',
  restart_skipped: 'monitoring.kind.restartSkipped',
  lifecycle_operation_failed: 'monitoring.kind.lifecycleOperationFailed',
}

const ACTION_LABELS: Record<string, TranslationKey> = {
  alert: 'monitoring.action.alert',
  restart: 'monitoring.action.restart',
  disable: 'monitoring.action.autoDisable',
}

/** Time-relative text of an incident (TIME-002); the absolute stays in the tooltip. */
export function relativeTimestamp(iso: string, now: number): string {
  const parsed = Date.parse(iso)
  if (Number.isNaN(parsed)) return iso
  const seconds = Math.max(0, Math.round((now - parsed) / 1000))
  if (seconds < 10) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86_400)}d ago`
}

/** Nine-state mapping of one plugin line (arch. 16 §7, CUI-501). */
export function pluginHealthState(item: PluginHealthOverview): {
  state: FunctionalState
  warning: boolean
} {
  const base = pluginStateView(item.state as PluginState)
  if (item.error !== null) return { state: 'unknown', warning: false }
  if (item.state === 'active' || item.state === 'paused') {
    if (item.status === 'failed') return { state: 'failed', warning: false }
    if (item.status === 'degraded') return { state: base.uiState, warning: true }
  }
  return { state: base.uiState, warning: base.warningLevel === 'warning' }
}

/** Aggregate level of the ecosystem (CUI-202): failure wins, then degradation. */
export function aggregateHealth(
  health: GlobalHealthReport | null,
  plugins: readonly PluginHealthOverview[],
): HealthAggregate {
  const summary = health?.health ?? null
  const fromPlugins = { degraded: 0, failed: 0 }
  for (const item of plugins) {
    const view = pluginHealthState(item)
    if (view.state === 'failed') fromPlugins.failed += 1
    else if (view.warning) fromPlugins.degraded += 1
  }
  const degraded = summary?.degraded ?? fromPlugins.degraded
  const failed = summary?.failed ?? fromPlugins.failed
  const total = summary?.plugins_tracked ?? plugins.length
  const healthy = summary?.healthy ?? Math.max(0, total - degraded - failed)
  const level: HealthLevel = failed > 0 ? 'failed' : degraded > 0 ? 'degraded' : 'healthy'
  return {
    state: level === 'failed' ? 'failed' : level === 'degraded' ? 'running' : 'completed',
    level,
    healthy,
    degraded,
    failed,
    total,
  }
}

/** Apply one `plugin.<id>.health.changed` payload to the matching line only
 * (DASH-008: no global re-render, no refetch).
 */
export function applyHealthEvent(
  plugins: readonly PluginHealthOverview[],
  payload: Record<string, unknown>,
): PluginHealthOverview[] {
  const pluginId = typeof payload['plugin_id'] === 'string' ? payload['plugin_id'] : ''
  const status = typeof payload['status'] === 'string' ? payload['status'] : null
  if (pluginId === '' || status === null) return [...plugins]
  return plugins.map((item) =>
    item.plugin_id === pluginId
      ? {
          ...item,
          status,
          cause: typeof payload['cause'] === 'string' ? payload['cause'] : item.cause,
          consecutive_failures:
            typeof payload['consecutive_failures'] === 'number'
              ? payload['consecutive_failures']
              : item.consecutive_failures,
        }
      : item,
  )
}

/** Canonical state of an incident severity (COLOR-STATE-003). */
export function severityState(severity: string, action: string | null): FunctionalState {
  if (action === 'disable') return 'failed'
  return severity === 'failure' ? 'failed' : 'pending'
}

/** Remove anything stack-shaped from a cause (ERR-003: never a raw stack). */
export function structuredCause(cause: string): string {
  const kept = cause
    .split(/\r?\n/)
    .filter((line) => !/^\s*(Traceback|File "|at\s+\S+\s+\()/.test(line))
    .join(' ')
  return kept.replace(/\s+/g, ' ').trim()
}

/** Short summary of a cause (ERR-002), already sanitised. */
export function causeSummary(cause: string, max = 160): string {
  const clean = structuredCause(cause)
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean
}

function scalar(value: unknown): string | null {
  if (typeof value === 'string') return structuredCause(value).slice(0, 300) || null
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return null
}

const DETAIL_LABELS: Record<string, TranslationKey> = {
  timeout: 'monitoring.detail.timeout',
  timeout_seconds: 'monitoring.detail.timeoutSeconds',
  error_type: 'monitoring.detail.errorType',
  lag_seconds: 'monitoring.detail.lagSeconds',
  suspect: 'monitoring.detail.suspect',
  since_seconds: 'monitoring.detail.sinceSeconds',
  exit_code: 'monitoring.detail.exitCode',
  signal: 'monitoring.detail.signal',
  reason: 'monitoring.detail.reason',
  pid: 'monitoring.detail.pid',
  declared_status: 'monitoring.detail.declaredStatus',
  abandoned_threads: 'monitoring.detail.abandonedThreads',
  operation: 'monitoring.detail.operation',
}

function detailRows(details: Record<string, unknown>): { labelKey: TranslationKey; value: string }[] {
  const rows: { labelKey: TranslationKey; value: string }[] = []
  for (const [key, raw] of Object.entries(details)) {
    const labelKey = DETAIL_LABELS[key]
    if (labelKey === undefined) continue
    const value = scalar(raw)
    if (value === null) continue
    rows.push({ labelKey, value })
  }
  return rows
}

/** Strict projection of one persisted incident (never a raw stack). */
export function incidentView(incident: HealthIncident, now: number): IncidentView {
  const sourceIsCore = incident.plugin_id === 'core'
  const autoDisabled =
    incident.action === 'disable' || (incident.result?.startsWith('disabled') ?? false)
  const action = autoDisabled ? 'disable' : incident.action
  return {
    id: incident.incident_id,
    timestamp: incident.timestamp,
    relativeTime: relativeTimestamp(incident.timestamp, now),
    absoluteTime: incident.timestamp,
    source: incident.plugin_id,
    sourceIsCore,
    pluginLink: sourceIsCore ? null : `/plugins/${encodeURIComponent(incident.plugin_id)}`,
    kind: incident.kind,
    kindLabelKey: KIND_LABELS[incident.kind] ?? 'monitoring.kind.unknown',
    severityState: severityState(incident.severity, action),
    severityLabelKey:
      autoDisabled
        ? 'monitoring.severity.autoDisabled'
        : incident.severity === 'failure'
          ? 'monitoring.severity.failure'
          : 'monitoring.severity.degraded',
    action,
    actionLabelKey:
      action !== null && ACTION_LABELS[action] !== undefined
        ? ACTION_LABELS[action]!
        : 'monitoring.action.none',
    result: incident.result,
    invocationId: incident.invocation_id,
    cause: causeSummary(incident.cause),
    autoDisabled,
    detailRows: detailRows(incident.details),
  }
}

/** Filter then sort newest-first (DATA-003). */
export function filterIncidents(
  incidents: readonly HealthIncident[],
  filters: IncidentFilters,
  now: number,
): HealthIncident[] {
  const periodSeconds = filters.period === 'all' ? 0 : Number(filters.period)
  const cutoff = periodSeconds > 0 ? now - periodSeconds * 1000 : 0
  const term = filters.search.trim().toLowerCase()
  return incidents
    .filter((incident) => {
      if (filters.plugin !== 'all' && incident.plugin_id !== filters.plugin) return false
      const autoDisabled =
        incident.action === 'disable' || (incident.result?.startsWith('disabled') ?? false)
      if (filters.severity === 'degraded' && incident.severity !== 'degraded') return false
      if (filters.severity === 'failed' && incident.severity !== 'failure') return false
      if (filters.severity === 'restart' && incident.action !== 'restart') return false
      if (filters.severity === 'auto-disable' && !autoDisabled) return false
      if (cutoff > 0 && Date.parse(incident.timestamp) < cutoff) return false
      if (term.length === 0) return true
      const haystack = [
        incident.cause,
        incident.plugin_id,
        incident.kind,
        incident.invocation_id ?? '',
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(term)
    })
    .sort((left, right) => Date.parse(right.timestamp) - Date.parse(left.timestamp))
}

/** Plugin ids present in the incident history (filter options). */
export function incidentPlugins(incidents: readonly HealthIncident[]): string[] {
  return [...new Set(incidents.map((incident) => incident.plugin_id))].sort()
}

/** Count incidents of the trailing window (24 h) by predicate. */
export function countRecent(
  incidents: readonly HealthIncident[],
  now: number,
  predicate: (incident: HealthIncident) => boolean = () => true,
): number {
  const cutoff = now - 24 * 3600 * 1000
  return incidents.filter(
    (incident) => Date.parse(incident.timestamp) >= cutoff && predicate(incident),
  ).length
}

/**
 * The six cards of UI 11 §2. Non-measurable metrics are « — » with the
 * explicit in-process tooltip: they are never 0 and never hidden (MON-005).
 */
export function buildMonitoringMetrics(params: {
  health: GlobalHealthReport | null
  plugins: readonly PluginHealthOverview[]
  incidents: readonly HealthIncident[]
  now: number
}): MonitoringMetric[] {
  const aggregate = aggregateHealth(params.health, params.plugins)
  const restarts = countRecent(params.incidents, params.now, (item) => item.action === 'restart')
  const incidents24h = countRecent(params.incidents, params.now)
  const pluginsError =
    params.health?.health !== undefined && params.health.health !== null
      ? params.health.health.failed
      : aggregate.failed
  return [
    {
      id: 'overall',
      labelKey: 'monitoring.metric.overall',
      value: `${aggregate.healthy}/${aggregate.total}`,
      status: aggregate.state,
      target: '/monitoring',
      missingTooltipKey: null,
    },
    {
      id: 'pluginsError',
      labelKey: 'monitoring.metric.pluginsError',
      value: String(pluginsError),
      status: pluginsError > 0 ? 'failed' : 'completed',
      target: '/plugins',
      missingTooltipKey: null,
    },
    {
      id: 'incidents24h',
      labelKey: 'monitoring.metric.incidents24h',
      value: String(incidents24h),
      status: incidents24h > 0 ? 'pending' : 'completed',
      target: '/monitoring',
      missingTooltipKey: null,
    },
    {
      id: 'restarts24h',
      labelKey: 'monitoring.metric.restarts24h',
      value: String(restarts),
      status: restarts > 0 ? 'pending' : 'completed',
      target: '/monitoring',
      missingTooltipKey: null,
    },
    {
      id: 'latencyP95',
      labelKey: 'monitoring.metric.latencyP95',
      value: null,
      status: 'unknown',
      target: '/api',
      missingTooltipKey: 'monitoring.metric.notMeasurable',
    },
    {
      id: 'mcpErrors',
      labelKey: 'monitoring.metric.mcpErrors',
      value: null,
      status: 'unknown',
      target: '/mcp',
      missingTooltipKey: 'monitoring.metric.notMeasurable',
    },
  ]
}

/** Policy summary of a side-panel line (heartbeat, tolerance, on_failure). */
export function policySummary(item: PluginHealthOverview): string {
  const policy = item.policy
  if (policy === null) return '—'
  return [
    `hb ${policy.heartbeat_interval}s`,
    `tol ${policy.miss_tolerance}`,
    `on failure: ${policy.on_failure}`,
  ].join(' · ')
}
