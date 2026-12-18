/**
 * Typed contracts of the API Gateway page (prompt 07-03, ui 09).
 *
 * Mirror of the discovery projections of 07-01 (`GET /api/plugins`) and of
 * the named-key administration surface of 07-02 (`/api/core/api-keys`).
 * Types only: the page never decides routing or authorization (ARCH-001,
 * CUI-1701) — it renders what the Core routes.
 */

/** One route of an API surface (`GET /api/plugins` inventory). */
export interface ApiInventoryRoute {
  method: string
  /** Relative path (template form), e.g. `/pulls/{owner}`. */
  path: string
  summary: string
}

/** One API surface (a `kind: api` capability) of a serving plugin. */
export interface ApiInventorySurface {
  name: string
  major: number
  version: string
  /** Canonical capability reference `api:<plugin>:<name>@<major>`. */
  ref: string
  routes: ApiInventoryRoute[]
}

/** One serving plugin and its active API surfaces. */
export interface ApiInventoryPlugin {
  plugin_id: string
  name: string | null
  version: string | null
  state: string
  execution_mode: string
  apis: ApiInventorySurface[]
}

/** `GET /api/plugins` answer. */
export interface ApiInventoryResponse {
  plugins: ApiInventoryPlugin[]
}

/**
 * One named external key, metadata only (`GET /api/core/api-keys`, 07-02).
 * The secret is never part of this projection (CUI-905/SEC-004).
 */
export interface ApiKey {
  key_id: string
  name: string
  principal: string
  state: string
  created_at: string
  created_by: string
  last_used_at: string | null
  revoked_at: string | null
  revoked_by: string | null
}

/** `GET /api/core/api-keys` answer (every key in every state). */
export interface ApiKeyListResponse {
  items: ApiKey[]
  total: number
}

/** `POST /api/core/api-keys` answer: metadata **plus the one-time secret**. */
export interface ApiKeyCreated extends ApiKey {
  secret: string
}

/** CUI-901 health of one route, derived from the provider plugin state. */
export type ApiRouteHealth = 'active' | 'down' | 'error'

/** One row of the routes table (flattened inventory + derived state). */
export interface ApiRouteRow {
  /** Stable key `plugin|api|major|method|path`. */
  key: string
  pluginId: string
  pluginName: string
  pluginState: string
  apiName: string
  major: number
  version: string | null
  surfaceRef: string
  method: string
  /** Relative path (template form). */
  path: string
  /** Full exposed path `/api/plugins/<id>/<api>/v<major><path>`. */
  fullPath: string
  summary: string
  health: ApiRouteHealth
  /** Canonical code of the tooltip (arch. 10 §9). */
  errorCode: string
  /** Human explanation paired with the canonical code. */
  stateLabel: string
  /** Errors observed in the last 24 h; `null` when not measurable. */
  errors24h: number | null
}

/** One aggregated API error row of the « Erreurs récentes » tab (CUI-903). */
export interface ApiErrorRow {
  id: string
  timestamp: string
  /** Route or surface reference when it can be derived from the Core log. */
  route: string | null
  /** Canonical code (arch. 10 §9) only. */
  code: string
  requestId: string | null
  pluginId: string | null
  /** Exploitable message (ERR-002) — never a raw exception. */
  message: string
  /** Collapsed technical detail (ERR-003) — masked exception text. */
  technical: string | null
  /** Derived logger of the Core entry (for the log link). */
  logger: string
}

/** One manifest/registrations discrepancy (CUI-902, MANIFEST-001). */
export interface ApiInconsistency {
  pluginId: string
  pluginName: string
  /** The surface reference in cause (`api:<id>:<name>@<major>`). */
  surfaceRef: string
  /** `missing`: declared but not registered; `undeclared`: registered but not declared. */
  kind: 'missing' | 'undeclared'
}
