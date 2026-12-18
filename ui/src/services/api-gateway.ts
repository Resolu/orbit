/**
 * API Gateway page projections (prompt 07-03, ui 09).
 *
 * Pure helpers: the page only **reveals** what the Core routes (DEC-V07).
 * The route state is always derived from the provider plugin state
 * (CUI-901) — never stored as a route-owned truth; the errors are
 * projected from the Core diagnostic logs (same source as monitoring,
 * filtered on the API domain, CUI-903) and never from a raw exception.
 */
import type { FunctionalState } from '@/components/ds/types'
import type { LogEntry } from '@/types/core-api'
import type {
  ApiErrorRow,
  ApiInconsistency,
  ApiInventoryPlugin,
  ApiRouteHealth,
  ApiRouteRow,
} from '@/types/api-gateway'

/** Canonical error catalogue (arch. 10 §9) mirrored from the Core. */
const CANONICAL_CODES = new Set([
  'NOT_FOUND',
  'PLUGIN_INACTIVE',
  'CAPABILITY_UNAVAILABLE',
  'UNAUTHENTICATED',
  'PERMISSION_DENIED',
  'VALIDATION_FAILED',
  'RATE_LIMITED',
  'PLUGIN_ERROR',
  'TIMEOUT',
  'INTERNAL',
])

export interface RouteHealth {
  health: ApiRouteHealth
  uiState: FunctionalState
  code: string
  label: string
}

/**
 * CUI-901: the route health is a **reflection** of the provider plugin
 * state (arch. 10 §4) with the canonical code of arch. 10 §9:
 * - `active`  — plugin active (or degraded but serving);
 * - `down`    — stopped/paused/disabled… → 503, `PLUGIN_INACTIVE`;
 * - `error`   — failed/invalid plugin → `PLUGIN_ERROR`.
 */
export function routeHealthFromPluginState(state: string, pluginId: string): RouteHealth {
  if (state === 'active') {
    return {
      health: 'active',
      uiState: 'running',
      code: 'OK',
      label: `Active — plugin ${pluginId} is serving requests`,
    }
  }
  if (state === 'degraded') {
    return {
      health: 'error',
      uiState: 'failed',
      code: 'PLUGIN_ERROR',
      label: `PLUGIN_ERROR — plugin ${pluginId} is degraded (serving with failures)`,
    }
  }
  if (state === 'failed' || state === 'installed_invalid') {
    return {
      health: 'error',
      uiState: 'failed',
      code: 'PLUGIN_ERROR',
      label: `PLUGIN_ERROR — plugin ${pluginId} is in failure (${state})`,
    }
  }
  return {
    health: 'down',
    uiState: 'offline',
    code: 'PLUGIN_INACTIVE',
    label: `PLUGIN_INACTIVE — plugin ${pluginId} is not serving requests (${state})`,
  }
}

/** Full exposed path of one route (`/api/plugins/<id>/<api>/v<major><path>`). */
export function fullRoutePath(
  pluginId: string,
  apiName: string,
  major: number,
  path: string,
): string {
  return `/api/plugins/${pluginId}/${apiName}/v${major}${path === '/' ? '' : path}`
}

function routeKey(pluginId: string, apiName: string, major: number, method: string, path: string): string {
  return `${pluginId}|${apiName}|${major}|${method}|${path}`
}

export interface BuildRouteRowsInput {
  inventory: readonly ApiInventoryPlugin[]
  /** Every plugin state from `GET /api/core/plugins` (serving or not). */
  pluginStates: Readonly<Record<string, string>>
  pluginNames?: Readonly<Record<string, string>>
  /**
   * Previously displayed rows: a route of an installed plugin that stops
   * serving leaves the inventory (07-01 withdraws the surface) but stays
   * displayed as `down` (CUI-901/ui 09 wireframe) until the plugin leaves
   * the registry. Only the route identity is retained; the **state** is
   * recomputed from the Core plugin state on every build.
   */
  previous?: readonly ApiRouteRow[]
  /** Errors observed in the last 24 h, keyed by plugin id. */
  errors24h?: Readonly<Record<string, number>>
}

/**
 * Flatten the discovery inventory into route rows (CUI-901/CUI-902) and
 * merge the retained `down` rows of still-installed plugins. A plugin that
 * is no longer in the registry loses its rows (no zombie line).
 */
export function buildRouteRows(input: BuildRouteRowsInput): ApiRouteRow[] {
  const rows = new Map<string, ApiRouteRow>()
  const knownPlugins = input.pluginStates

  const makeRow = (
    pluginId: string,
    pluginName: string,
    apiName: string,
    major: number,
    version: string | null,
    surfaceRef: string,
    method: string,
    path: string,
    summary: string,
  ): ApiRouteRow => {
    const pluginState = knownPlugins[pluginId] ?? 'absent'
    const health = routeHealthFromPluginState(pluginState, pluginId)
    return {
      key: routeKey(pluginId, apiName, major, method, path),
      pluginId,
      pluginName,
      pluginState,
      apiName,
      major,
      version,
      surfaceRef,
      method,
      path,
      fullPath: fullRoutePath(pluginId, apiName, major, path),
      summary,
      health: health.health,
      errorCode: health.code,
      stateLabel: health.label,
      errors24h:
        input.errors24h !== undefined ? (input.errors24h[surfaceRef] ?? 0) : null,
    }
  }

  for (const plugin of input.inventory) {
    const pluginName = plugin.name ?? input.pluginNames?.[plugin.plugin_id] ?? plugin.plugin_id
    for (const surface of plugin.apis) {
      for (const route of surface.routes) {
        const row = makeRow(
          plugin.plugin_id,
          pluginName,
          surface.name,
          surface.major,
          surface.version,
          surface.ref,
          route.method,
          route.path,
          route.summary,
        )
        rows.set(row.key, row)
      }
    }
  }

  for (const previous of input.previous ?? []) {
    if (rows.has(previous.key)) continue
    // Retain only while the plugin is still installed (any state) and no
    // longer serving: the state is recomputed, never copied. An uninstalled
    // or absent plugin loses its rows immediately (no zombie line).
    const state = knownPlugins[previous.pluginId]
    if (state === undefined || state === 'absent' || state === 'uninstalled_data') continue
    if (state === 'active' || state === 'degraded') continue
    rows.set(
      previous.key,
      makeRow(
        previous.pluginId,
        previous.pluginName,
        previous.apiName,
        previous.major,
        previous.version,
        previous.surfaceRef,
        previous.method,
        previous.path,
        previous.summary,
      ),
    )
  }

  return [...rows.values()].sort(
    (a, b) =>
      a.pluginId.localeCompare(b.pluginId) ||
      a.apiName.localeCompare(b.apiName) ||
      a.major - b.major ||
      a.path.localeCompare(b.path) ||
      a.method.localeCompare(b.method),
  )
}

/** Provider names map from the plugin list projection. */
export function pluginNamesMap(
  plugins: readonly { plugin_id: string; name: string | null }[],
): Record<string, string> {
  const map: Record<string, string> = {}
  for (const plugin of plugins) map[plugin.plugin_id] = plugin.name ?? plugin.plugin_id
  return map
}

/** State map from the plugin list projection. */
export function pluginStatesMap(
  plugins: readonly { plugin_id: string; state: string }[],
): Record<string, string> {
  const map: Record<string, string> = {}
  for (const plugin of plugins) map[plugin.plugin_id] = plugin.state
  return map
}

// ------------------------------------------------------------- errors ---

/** Logger prefixes of the API domain in the Core logs. */
const API_LOGGERS = ['orbit.core.api_gateway', 'orbit.core.http', 'orbit.core.api']

function correlationOf(entry: LogEntry): Record<string, string> {
  const map: Record<string, string> = {}
  for (const [key, value] of Object.entries(entry.correlation ?? {})) {
    if (typeof value === 'string') map[key] = value
  }
  return map
}

function fieldString(entry: LogEntry, keys: readonly string[]): string | null {
  for (const key of keys) {
    const value = entry.fields?.[key]
    if (typeof value === 'string' && value !== '') return value
  }
  return null
}

/** Request id of a Core log entry (correlation scope of the middleware). */
export function requestIdOf(entry: LogEntry): string | null {
  const correlation = correlationOf(entry)
  return (
    correlation['request_id'] ??
    fieldString(entry, ['request_id', 'requestId']) ??
    entry.message.match(/\breq_[0-9a-f]{32}\b/)?.[0] ??
    null
  )
}

/** `api:<plugin>:<name>@<major>` parsed from a Core log message. */
function surfaceRefFromLog(entry: LogEntry): { pluginId: string; ref: string } | null {
  const match = entry.message.match(/\bapi:([A-Za-z0-9_.-]+):([A-Za-z0-9_.-]+)@(\d+)\b/)
  if (match === null) return null
  const [, pluginId, name, major] = match
  return { pluginId: pluginId ?? '', ref: `api:${pluginId}:${name}@${major}` }
}

/**
 * Is this Core log entry part of the API domain? The API gateway logs its
 * own failures; the invocation pipeline logs handler failures/timeouts for
 * every capability and is kept only when it carries an API surface ref.
 */
export function isApiDomainLog(entry: LogEntry): boolean {
  if (API_LOGGERS.some((prefix) => entry.logger === prefix || entry.logger.startsWith(`${prefix}.`))) {
    return true
  }
  return entry.logger.startsWith('orbit.core.permissions.invocation') && surfaceRefFromLog(entry) !== null
}

/**
 * Canonical code of one API-domain log entry (arch. 10 §9). Only the
 * closed catalogue is ever returned: an explicit Core field wins, then the
 * known pipeline messages; anything else is `INTERNAL` (never a raw text).
 */
export function canonicalCodeOf(entry: LogEntry): string {
  const explicit =
    fieldString(entry, ['code', 'error_code']) ??
    (typeof entry.fields?.['error'] === 'object' && entry.fields['error'] !== null
      ? fieldString(
          { ...entry, fields: entry.fields['error'] as Record<string, unknown> },
          ['code', 'error_code'],
        )
      : null)
  if (explicit !== null && CANONICAL_CODES.has(explicit)) return explicit
  const message = entry.message.toLowerCase()
  if (message.includes('timed out') || message.includes('timeout')) return 'TIMEOUT'
  if (message.includes('permission denied') || message.includes('denied')) return 'PERMISSION_DENIED'
  if (message.includes('validation')) return 'VALIDATION_FAILED'
  if (message.includes('not found') || message.includes('unknown')) return 'NOT_FOUND'
  if (message.includes('handler failed') || message.includes('handler')) return 'PLUGIN_ERROR'
  if (message.includes('quota') || message.includes('rate limit')) return 'RATE_LIMITED'
  if (message.includes('inactive') || message.includes('not serving')) return 'PLUGIN_INACTIVE'
  return 'INTERNAL'
}

/** Plugin id of an API-domain log entry (never from a plugin-supplied field). */
export function pluginIdOf(entry: LogEntry): string | null {
  const surface = surfaceRefFromLog(entry)
  if (surface !== null) return surface.pluginId
  if (entry.plugin_id !== null && entry.plugin_id !== undefined) return entry.plugin_id
  const quoted = entry.message.match(/plugin ['"]?([A-Za-z0-9_.-]+)['"]?/)
  return quoted?.[1] ?? null
}

/**
 * Project one Core log entry into an aggregated API error row (CUI-903):
 * canonical code, copyable `request_id`, exploitable message and the
 * technical detail kept aside for the collapsed block (ERR-002/003).
 */
export function apiErrorFromLog(entry: LogEntry): ApiErrorRow | null {
  if (!isApiDomainLog(entry)) return null
  const level = entry.level.toLowerCase()
  if (level !== 'error' && level !== 'warn' && level !== 'warning' && level !== 'critical') return null
  const surface = surfaceRefFromLog(entry)
  return {
    id: entry.id,
    timestamp: entry.ts,
    route: surface?.ref ?? null,
    code: canonicalCodeOf(entry),
    requestId: requestIdOf(entry),
    pluginId: pluginIdOf(entry),
    message: entry.message,
    technical: entry.exception ?? null,
    logger: entry.logger,
  }
}

/** Project and de-duplicate the API error rows of a log page. */
export function apiErrorsFromLogs(entries: readonly LogEntry[]): ApiErrorRow[] {
  const seen = new Set<string>()
  const rows: ApiErrorRow[] = []
  for (const entry of entries) {
    const row = apiErrorFromLog(entry)
    if (row === null || seen.has(row.id)) continue
    seen.add(row.id)
    rows.push(row)
  }
  return rows.sort((a, b) => (a.timestamp < b.timestamp ? 1 : a.timestamp > b.timestamp ? -1 : 0))
}

/** Error count per API surface over the loaded window (routes table column). */
export function errorCountsBySurface(rows: readonly ApiErrorRow[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const row of rows) {
    if (row.route === null) continue
    counts[row.route] = (counts[row.route] ?? 0) + 1
  }
  return counts
}

// --------------------------------------------------------- inconsistencies ---
export interface PluginManifestProjection {
  plugin_id: string
  name: string | null
  state: string
  active_registrations: readonly string[]
  capabilities: readonly { kind: string; name: string }[]
}

/**
 * CUI-902: compare the manifest-declared API capabilities with the active
 * registrations of a plugin in a failure state. A declared surface that
 * was never registered (MANIFEST-001) is surfaced as a banner, never as a
 * route line (the Core refused it).
 */
export function inconsistenciesOf(plugin: PluginManifestProjection): ApiInconsistency[] {
  if (plugin.state !== 'failed' && plugin.state !== 'installed_invalid' && plugin.state !== 'degraded') {
    return []
  }
  const registered = new Set(plugin.active_registrations)
  const declared = plugin.capabilities.filter((capability) => capability.kind === 'api')
  const result: ApiInconsistency[] = []
  for (const capability of declared) {
    const isRegistered = [...registered].some((ref) => ref.startsWith(`api:${plugin.plugin_id}:${capability.name}@`))
    if (isRegistered) continue
    result.push({
      pluginId: plugin.plugin_id,
      pluginName: plugin.name ?? plugin.plugin_id,
      surfaceRef: `api:${plugin.plugin_id}:${capability.name}@?`,
      kind: 'missing',
    })
  }
  return result
}

// ------------------------------------------------------------- contracts ---

/** Declared request/response schemas of one route (CUI-904, CAP-002). */
export interface RouteContract {
  request: unknown | null
  response: unknown | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/**
 * Extract the **declared** schemas of one operation from the plugin OpenAPI
 * document (07-01). Only what the plugin declared is shown (CUI-904):
 * absent schemas stay `null`, nothing is inferred from a handler.
 */
export function routeContractFromOpenApi(
  document: Record<string, unknown>,
  fullPath: string,
  method: string,
): RouteContract {
  const paths = document['paths']
  if (!isRecord(paths) || !isRecord(paths[fullPath])) return { request: null, response: null }
  const operation = paths[fullPath][method.toLowerCase()]
  if (!isRecord(operation)) return { request: null, response: null }

  const requestBody = operation['requestBody']
  const request =
    isRecord(requestBody) && isRecord(requestBody['content'])
      ? (requestBody['content'] as Record<string, unknown>)['application/json']
      : null
  const requestSchema = isRecord(request) ? (request['schema'] ?? null) : null

  const responses = operation['responses']
  let responseSchema: unknown = null
  if (isRecord(responses) && isRecord(responses['200'])) {
    const ok = responses['200']
    const content = ok['content']
    if (isRecord(content) && isRecord(content['application/json'])) {
      responseSchema = content['application/json']['schema'] ?? null
    }
  }
  return { request: requestSchema, response: responseSchema }
}
