/**
 * Typed contract of the Core administration API (prompt 04-04).
 *
 * Mirror of the pydantic schemas served on `/api/core/openapi.json`
 * (core/src/orbit/core/api/models.py) and of the canonical error catalogue
 * of arch. 10 §9. Types only — no business logic lives in the UI Host
 * (ARCH-001); the pages of 04-05/04-06/04-07 consume these types.
 */

/** Closed catalogue of the canonical error codes (arch. 10 §9, API-ERR-001). */
export const CANONICAL_ERROR_CODES = [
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
] as const

export type CoreApiErrorCode = (typeof CANONICAL_ERROR_CODES)[number]

/** Persistent, transient and failure states of arch. 06 §1 (registry states). */
export const PLUGIN_STATES = [
  'absent',
  'installed',
  'installed_invalid',
  'disabled',
  'active',
  'paused',
  'uninstalled_data',
  'loading',
  'starting',
  'stopping',
  'pausing',
  'resuming',
  'unloading',
  'failed',
  'degraded',
] as const

export type PluginState = (typeof PLUGIN_STATES)[number]

/** Common error body of arch. 10 §9: `{error: {code, message, ...}}`. */
export interface ApiErrorBody {
  code: CoreApiErrorCode | string
  message: string
  plugin_id?: string
  request_id?: string
  details?: Record<string, unknown>
}

/** One entry of `GET /api/core/plugins` (registry summary projection). */
export interface PluginListItem {
  plugin_id: string
  name: string | null
  version: string | null
  state: PluginState
  cause: string | null
  execution_mode: string
  installed_at: string | null
  state_changed_at: string | null
}

/** Paginated plugin list (arch. 10 §10: `limit`/`cursor`). */
export interface PluginListResponse {
  items: PluginListItem[]
  total: number
  next_cursor: string | null
}

/** Data-space summary (arch. 15 §4 — sizes only, never content, CUI-1502). */
export interface PluginDataSummary {
  data_dir_exists: boolean
  size_bytes: number
}

/** One navigation view registered by the plugin (UiBridge, 03-02). */
export interface PluginViewRegistration {
  view_id: string
  label: string
  icon: string
  route: string
  section: string
  permission: string | null
  title: string | null
  description: string | null
  ui_version: string
}

/**
 * `GET /api/core/navigation`: read-only snapshot of the UiBridge registry
 * (prompt 03-02) plus the current plugin states map. Reconciliation source
 * of a (re)connecting UI client (DEC-T13, CUI-308) — 04-08.
 */
export interface NavigationSnapshot {
  views: PluginViewRegistration[]
  plugins: Record<string, PluginState>
}

/** `GET /api/core/plugins/{id}`: summary + diagnostics + views + data. */
export interface PluginDetail {
  plugin_id: string
  name: string | null
  version: string | null
  state: PluginState
  cause: string | null
  execution_mode: string
  installed_at: string | null
  state_changed_at: string | null
  transition_in_progress: boolean
  error_cause: Record<string, unknown> | null
  active_registrations: string[]
  recent_events: Array<Record<string, unknown>>
  load_warnings: string[]
  partial_unload: boolean
  partial_unload_message: string | null
  views: PluginViewRegistration[]
  data: PluginDataSummary
  /** Manifest metadata projection (04-06, CUI-507) — null when unreadable. */
  manifest: ManifestMetadata | null
}

/** Body of `POST /api/core/plugins/{id}/uninstall` (LC-008/DATA-001). */
export interface UninstallOptions {
  purge_data?: boolean
  /** Required alongside `purge_data: true` (irreversible purge). */
  confirmed?: boolean
}

/**
 * One declared capability of a plugin manifest (detail projection, 04-06
 * — CUI-507 expositions and CUI-508 adaptive tabs).
 */
export interface CapabilityMetadata {
  kind: string
  name: string
  description: string | null
}

/** Manifest metadata projection of the plugin detail (04-06, CUI-507). */
export interface ManifestMetadata {
  description: string | null
  author: string | null
  license: string | null
  homepage: string | null
  execution_mode: string | null
  orbit_min: string | null
  orbit_max: string | null
  sdk_min: string | null
  capabilities: CapabilityMetadata[]
  recommended_permissions: string[]
  recommended_tools: string[]
  config_schema_path: string | null
}

/** One declared pip package of the SEC-005 installation report (04-06). */
export interface InstallPackage {
  name: string
  version: string | null
  optional: boolean
}

/**
 * `POST /api/core/plugins/install/preflight` — the SEC-005 report shown
 * **before** acceptance (CUI-505). `blocking=true` forbids the
 * installation (invalid manifest or RT-005 conflict). The recommended
 * permissions are suggestions (DEC-V11) — checking them never authorises
 * anything (CUI-506).
 */
export interface InstallPreflightReport {
  plugin_id: string
  name: string
  version: string
  description: string
  author: string | null
  license: string | null
  execution_mode: string
  sha256: string
  packages: InstallPackage[]
  recommended_permissions: string[]
  recommended_tools: string[]
  tools: string[]
  capabilities: string[]
  manifest_valid: boolean
  manifest_issues: string[]
  dependencies_ok: boolean
  dependency_conflicts: string[]
  packages_checked: string[]
  dependency_warning: string
  blocking: boolean
  blocked_reason: string
}

/** `POST /api/core/plugins/install` — outcome of an accepted installation. */
export interface InstallOutcome {
  plugin_id: string | null
  state: string | null
  activated: boolean
  message: string
}

/** `202` answer of an asynchronous lifecycle action (arch. 06 §4, LC-004). */
export interface ActionAccepted {
  operation_id: string
  plugin_id: string
  operation: string
  status: string
  detail: string | null
}

/** Health of a single registered Core component. */
export interface ComponentHealth {
  name: string
  state: string
}

/** `GET /api/core/health` — extended report (backward compatible with 01-02). */
export interface GlobalHealthReport {
  status: string
  components: ComponentHealth[]
  plugins_by_state: Record<string, number> | null
  plugin_total: number | null
  uptime_seconds: number
  /** ISO 8601 UTC (TIME-001). */
  timestamp: string
}

/** One bounded health-history sample (arch. 16 §7). */
export interface PluginHealthSample {
  timestamp: string
  event_type: string
  status: string
  cause: string | null
}

/** `GET /api/core/plugins/{id}/health` — health + bounded history. */
export interface PluginHealthReport {
  plugin_id: string
  status: string
  state: PluginState
  timestamp: string
  history: PluginHealthSample[]
}

/**
 * Envelope of every `/api/core/events` frame (DEC-T15): per-connection
 * monotonically increasing `seq`, ISO 8601 UTC `ts` (TIME-001).
 */
export interface UiEventEnvelope<T = Record<string, unknown>> {
  seq: number
  type: string
  ts: string
  payload: T
}
