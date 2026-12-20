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

/** Honest in-process supervision limits (MON-005, ARCH-007). */
export interface HealthLimits {
  mode: string
  best_effort: boolean
  notes: string[]
  subprocess_recommended: boolean
}

/** Aggregated HealthMonitor summary carried by `GET /api/core/health`. */
export interface GlobalHealthSummary {
  plugins_tracked: number
  healthy: number
  degraded: number
  failed: number
  incidents_total: number
  limits: HealthLimits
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
  /** HealthMonitor summary (prompt 10-01); absent on older payloads. */
  health?: GlobalHealthSummary | null
}

/** Effective health policy of one plugin (arch. 16 §3). */
export interface HealthPolicy {
  heartbeat_interval: number
  check_interval: number
  miss_tolerance: number
  on_degraded: string
  on_failure: string
  restart_backoff: number
  restart_backoff_max: number
  max_consecutive_failures: number
  configured: boolean
}

/** One persisted health incident (arch. 16 §8) — never a raw stack (ERR-003). */
export interface HealthIncident {
  incident_id: string
  timestamp: string
  plugin_id: string
  kind: string
  severity: string
  cause: string
  details: Record<string, unknown>
  invocation_id: string | null
  action: string | null
  result: string | null
  consecutive_failures: number
}

/** `GET /api/core/health/incidents` (prompt 10-02). */
export interface HealthIncidentList {
  items: HealthIncident[]
  total: number
  limits: HealthLimits | null
}

/** One plugin line of the monitoring side panel (prompt 10-02). */
export interface PluginHealthOverview {
  plugin_id: string
  state: PluginState
  status: string | null
  cause: string | null
  consecutive_failures: number
  restart_attempts: number
  policy: HealthPolicy | null
  last_transition: string | null
  last_incident_at: string | null
  error: string | null
}

/** `GET /api/core/health/plugins` (prompt 10-02). */
export interface PluginHealthOverviewList {
  items: PluginHealthOverview[]
  limits: HealthLimits | null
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
  // Prompt 10-01 projection (optional: absent when the monitor is not wired).
  cause?: string | null
  consecutive_failures?: number
  policy?: HealthPolicy | null
  incidents?: HealthIncident[]
  limits?: HealthLimits | null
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

// ---------------------------------------------------------------------------
// Permissions (prompt 05-04, ui 08 — arch. 12 §6/§7 projections)
// ---------------------------------------------------------------------------

/** Registry states of a grant (arch. 12 §1 — never renamed by the UI). */
export type GrantState = 'active' | 'suspended' | 'revoked'

/** One grant of `GET /api/core/permissions/grants` (CUI-801: every state). */
export interface Grant {
  grant_id: string
  consumer: string
  provider: string
  capability: string
  scope: Record<string, unknown>
  state: GrantState
  granted_by: string
  granted_at: string
  reason: string
  suspended_at: string | null
  restored_at: string | null
  revoked_at: string | null
  updated_at: string | null
}

/** `GET /api/core/permissions/grants` answer. */
export interface GrantListResponse {
  items: Grant[]
  total: number
}

/** Body of `POST /api/core/permissions/grants` (CUI-803 modal). */
export interface GrantCreateInput {
  consumer: string
  capability: string
  reason?: string
  scope?: Record<string, unknown>
  /**
   * CUI-604/CONFIRM-002 (06-03): the traced confirmation of the reinforced
   * dialogue — a grant on a `risk: dangerous` tool is refused server-side
   * (422 + `grant.refused` audit entry) without it. The UI dialogue is
   * never the protection (CUI-1701).
   */
  dangerous_confirmed?: boolean
}

/** `POST …/grants` and `POST …/grants/{id}/revoke` answer. */
export interface GrantMutationResponse {
  grant: Grant
}

/**
 * One active capability of the inventory (`GET
 * /api/core/permissions/capabilities`, CAP-001 — discovery, never an
 * authorization). `risk` is `null` in v1 (the manifest schema carries no
 * `dangerous` flag yet — the tool registry of phase 06 fills it).
 */
export interface AdminCapability {
  ref: string
  kind: string
  provider_id: string
  name: string
  major: number
  version: string | null
  description: string
  status: string
  risk: 'safe' | 'effectful' | 'dangerous' | null
}

/** `GET /api/core/permissions/capabilities` answer. */
export interface AdminCapabilityListResponse {
  items: AdminCapability[]
  total: number
}

/** One access request of `GET /api/core/permissions/requests` (05-03). */
export interface AccessRequest {
  request_id: string
  consumer: string
  capability: string
  reason: string
  state: 'pending' | 'granted' | 'rejected'
  created_at: string
  updated_at: string
  decided_at: string | null
  decided_by: string | null
  grant_id: string | null
}

/** `GET /api/core/permissions/requests` answer. */
export interface AccessRequestListResponse {
  items: AccessRequest[]
  total: number
}

/** `POST …/requests/{id}/grant|reject` answer (CUI-804). */
export interface AccessRequestDecisionResponse {
  request: AccessRequest
  grant_id: string | null
}

/** `GET /api/core/permissions/check` — no-cache consultation (CUI-317). */
export interface PermissionCheck {
  allowed: boolean
  cause: string
  reason: string
  consumer: string
  capability: string
}

/** One AuditLog entry of the read-only history tab (CUI-805). */
export interface AuditEntry {
  entry_id: string
  ts: string
  principal: string
  object: string
  action: string
  result: string
  request_id: string | null
  invocation_id: string | null
  details: Record<string, unknown>
}

// ---------------------------------------------------------------------------
// Capabilities catalogue (prompt 04-09, ui 07 — arch. 11 §1/§4/§6 projections)
// ---------------------------------------------------------------------------

export interface CapabilityAccess {
  grants_active: number
  requests_pending: number
}

export interface CapabilityProvider {
  plugin_id: string
  plugin_name: string | null
  plugin_state: PluginState | string
}

export interface CapabilityAvailability {
  status: 'available' | 'unavailable' | 'withdrawn' | string
  label: string
  reason: string | null
  updated_at: string | null
  provider_state: PluginState | string
}

export interface CapabilityConsumer {
  consumer: string
  state: 'granted' | 'not_authorized' | 'request_pending'
  grant_id: string | null
  granted_at: string | null
  granted_by: string | null
  request_id: string | null
  reason: string | null
  requested_at: string | null
}

export interface CapabilityCatalogItem {
  ref: string
  kind: string
  provider: CapabilityProvider
  name: string
  major: number
  version: string | null
  description: string
  availability: CapabilityAvailability
  access: CapabilityAccess
}

export interface CapabilityCatalogResponse {
  items: CapabilityCatalogItem[]
  total: number
}

export interface CapabilityDetail extends CapabilityCatalogItem {
  consumers: CapabilityConsumer[]
  input_schema: Record<string, unknown>
  output_schema: Record<string, unknown>
  idempotent: boolean
  registered_at: string | null
  updated_at: string | null
}


// ---------------------------------------------------------------------------
// Tools catalogue (prompt 06-03, ui 06 — arch. 14 §2/§4/§5 projections)
// ---------------------------------------------------------------------------

/** Provider projection of one tool (CUI-601: distinct `core` badge, DEC-P12). */
export interface ToolProvider {
  plugin_id: string
  plugin_name: string | null
  plugin_state: string
  /** `true` for the virtual provider `core` — never linked to a plugin detail. */
  is_core: boolean
}

/** One row of `GET /api/core/tools` (ui 06 §2, CUI-601/602). */
export interface ToolCatalogItem {
  ref: string
  name: string
  provider: ToolProvider
  major: number
  version: string | null
  description: string
  /** `safe` | `effectful` | `dangerous` (arch. 14 §2); `null` when the
   * tool-specific metadata is not wired in this deployment. */
  risk: 'safe' | 'effectful' | 'dangerous' | null
  /** Forced to `true` for `dangerous` (TOOL-002). */
  audited: boolean
  idempotent: boolean
  timeout_default: number
  availability: CapabilityAvailability
  access: CapabilityAccess
}

/** `GET /api/core/tools` answer. */
export interface ToolCatalogResponse {
  items: ToolCatalogItem[]
  total: number
}

/** The most recent audited usage of one consumer on one tool (CUI-603). */
export interface ToolInvocationStamp {
  ts: string
  result: string
  invocation_id: string | null
  action: string
}

/** One consumer row of the « Accès par consommateur » union (CUI-603/104). */
export interface ToolConsumer {
  consumer: string
  state: 'granted' | 'request_pending' | 'not_authorized'
  grant_id: string | null
  granted_at: string | null
  granted_by: string | null
  request_id: string | null
  reason: string | null
  requested_at: string | null
  last_invocation: ToolInvocationStamp | null
}

/** `GET /api/core/tools/{ref}` detail (ui 06 §3, CUI-603/604). */
export interface ToolDetail {
  ref: string
  name: string
  provider: ToolProvider
  major: number
  version: string | null
  description: string
  risk: 'safe' | 'effectful' | 'dangerous' | null
  audited: boolean
  idempotent: boolean
  timeout_default: number
  availability: CapabilityAvailability
  access: CapabilityAccess
  consumers: ToolConsumer[]
  input_schema: Record<string, unknown>
  output_schema: Record<string, unknown>
  registered_at: string | null
  updated_at: string | null
}

/** One manifest `recommends.tools` suggestion (06-01, CUI-506 — no right). */
export interface ToolRecommendation {
  ref: string
  provider: string
  name: string
  registered: boolean
  description: string
  risk: 'safe' | 'effectful' | 'dangerous' | null
  authorization_state: string
}

/** The recommendations of one consumer plugin. */
export interface ToolRecommendationGroup {
  plugin_id: string
  plugin_name: string
  state: string
  tools: ToolRecommendation[]
}

/** `GET /api/core/tools/recommendations` answer. */
export interface ToolRecommendationsResponse {
  items: ToolRecommendationGroup[]
  total: number
}


/** `GET /api/core/permissions/audit` answer. */
export interface AuditListResponse {
  items: AuditEntry[]
  total: number
}

// ---------------------------------------------------------------------------
// Logs (prompt 04-10, ui 12 / arch. 03 §6) — diagnostic, NOT audit (CUI-1205)
// ---------------------------------------------------------------------------

export type LogLevel = 'trace' | 'debug' | 'info' | 'warn' | 'error'

export interface LogEntry {
  id: string
  ts: string
  level: LogLevel | string
  logger: string
  source: 'core' | 'plugins' | string
  plugin_id: string | null
  message: string
  correlation: Record<string, string>
  fields: Record<string, unknown>
  exception: string | null
}

export interface LogListResponse {
  items: LogEntry[]
  total: number
  truncated: boolean
  sources: string[]
  retention_days: number
}

export interface LogSourcesResponse {
  sources: string[]
  plugins: string[]
}

// ---------------------------------------------------------------------------
// Settings (prompt 04-11, ui 14 / arch. 15 §2)
// ---------------------------------------------------------------------------

/** Log level accepted by the Core configuration schema (CFG-001). */
export type ConfigLogLevel = 'debug' | 'info' | 'warning' | 'error' | 'critical'

/** JSON projection of `[plugins]` (per-plugin overrides stay opaque here). */
export interface PluginsConfigPayload {
  auto_activate: boolean
  stop_timeout_seconds: number
  overrides: Record<string, Record<string, unknown>>
}

/** JSON projection of the global `orbit.toml` configuration (schema v1). */
export interface OrbitConfigPayload {
  schema_version: number
  server: { host: string; port: number }
  plugins: PluginsConfigPayload
  events: { subscriber_buffer: number }
  logs: { level: ConfigLogLevel | string; retention_days: number }
}

/** `GET /api/core/config` — effective config + defaults + restart fields. */
export interface ConfigurationSnapshot {
  config: OrbitConfigPayload
  defaults: OrbitConfigPayload
  config_path: string
  schema_version: number
  restart_required_fields: string[]
}

/** `PUT /api/core/config` answer (CUI-1401/1403). */
export interface ConfigurationUpdateResult {
  config: OrbitConfigPayload
  changed: string[]
  restart_required: boolean
  restart_required_fields: string[]
  config_path: string
}

/** `GET /api/core/plugins/{id}/config` (prompt 15-10). */
export interface PluginConfigSnapshot {
  plugin_id: string
  /** Effective configuration, every secret masked as `***`. */
  config: Record<string, unknown>
  /** SHA-256 hex digest of the effective configuration (optimistic save). */
  revision: string
  schema: Record<string, unknown> | null
  defaults: Record<string, unknown>
  source: string
}

/** `PUT /api/core/plugins/{id}/config` answer (prompt 15-10). */
export interface PluginConfigUpdateResult {
  saved: boolean
  revision: string
  config: Record<string, unknown>
}

/** `GET /api/core/system/info` (read-only environment projection). */
export interface SystemInfo {
  core_version: string
  sdk_version: string
  python_version: string
  implementation: string
  platform: string
  architecture: string
  home: string
  plugins_dir: string
  config_path: string
  uptime_seconds: number
  restart_supported: boolean
}

/** `POST /api/core/system/restart` (accepted before the shutdown). */
export interface RestartResult {
  accepted: boolean
  mode: string
  message: string
}

/** `POST /api/core/system/check-updates` (honest v1 status). */
export interface UpdateCheckResult {
  checked: boolean
  current_version: string
  latest_version: string | null
  update_available: boolean
  status: string
  message: string
}


/** Payload of `core.grant.changed` (prompt 05-01, arch. 12 §6). */
export interface GrantChangedPayload {
  grant_id: string
  consumer: string
  provider: string
  capability: string
  state: string
  action: string
}

/** Payload of `core.access.request.created` (prompt 05-03, arch. 11 §4). */
export interface AccessRequestCreatedPayload {
  request_id: string
  consumer: string
  capability: string
  reason: string
  created_at: string
}

/** Payload of `core.access.request.decided` (prompt 05-03, CUI-804). */
export interface AccessRequestDecidedPayload {
  request_id: string
  consumer: string
  capability: string
  decision: 'granted' | 'rejected'
  decided_by: string
  grant_id: string | null
}
