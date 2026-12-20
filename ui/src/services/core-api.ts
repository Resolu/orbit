/**
 * Typed HTTP client of the Core administration API (prompt 04-04).
 *
 * Consumed by the pages of 04-05/04-06/04-07. Every request carries the
 * loopback token (OQ-05: `Authorization: Bearer <token>`, refused by
 * default without it — API-AUTH-001). Every failure — network, HTTP or
 * malformed payload — surfaces as a typed {@link CoreApiError} carrying the
 * canonical code of arch. 10 §9 and the `request_id` correlation handle;
 * no raw exception, no stack trace, no system path ever crosses here
 * (API-ERR-002, CUI-202).
 */

import { coreApiBase, coreToken } from '@/services/api-base'
import { markAuthRejected, uiTokenProvider } from '@/services/auth-token'
import {
  CANONICAL_ERROR_CODES,
  type ActionAccepted,
  type AccessRequestDecisionResponse,
  type AccessRequestListResponse,
  type AdminCapabilityListResponse,
  type CapabilityCatalogResponse,
  type CapabilityDetail,
  type ApiErrorBody,
  type AuditListResponse,
  type ConfigurationSnapshot,
  type ConfigurationUpdateResult,
  type CoreApiErrorCode,
  type GlobalHealthReport,
  type HealthIncidentList,
  type OrbitConfigPayload,
  type RestartResult,
  type SystemInfo,
  type UpdateCheckResult,
  type GrantCreateInput,
  type GrantListResponse,
  type GrantMutationResponse,
  type InstallOutcome,
  type InstallPreflightReport,
  type LogListResponse,
  type LogSourcesResponse,
  type NavigationSnapshot,
  type PermissionCheck,
  type PluginConfigSnapshot,
  type PluginConfigUpdateResult,
  type PluginDetail,
  type PluginHealthOverviewList,
  type PluginHealthReport,
  type PluginListResponse,
  type ToolCatalogResponse,
  type ToolDetail,
  type ToolRecommendationsResponse,
  type UninstallOptions,
} from '@/types/core-api'
import type {
  ActionRequest,
  ActionRequestListResponse,
  ActionRequestResponse,
  AppNotification,
  NotificationBulkReadResponse,
  NotificationCounters,
  NotificationListResponse,
  NotificationReadResponse,
} from '@/types/notifications'
import type {
  ApiInventoryResponse,
  ApiKey,
  ApiKeyCreated,
  ApiKeyListResponse,
} from '@/types/api-gateway'
import type {
  McpClientRevoke,
  McpExposureDetail,
  McpOverview,
  McpSessionAction,
} from '@/types/mcp'

/** URL-encoded query string of the defined filter values (empty → ''). */
function buildQuery(filters?: Record<string, string | number | undefined>): string {
  if (filters === undefined) return ''
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== '') query.set(key, String(value))
  }
  return query.size > 0 ? `?${query.toString()}` : ''
}

/** SEC-005 hard cap of an uploaded plugin archive (mirrors the Core). */
export const MAX_ARCHIVE_BYTES = 64 * 1024 * 1024

/** Fetch seam (injection for tests and for future transports). */
export type FetchLike = typeof fetch

/** Init payload of one call (`Parameters` keeps the DOM type out of this file). */
export type FetchInit = Parameters<FetchLike>[1]

/** Source of the loopback token (injected: dev server, settings, …). */
export type TokenProvider = () => string | null | Promise<string | null>

/** Typed failure of an administration call (arch. 10 §9). */
export class CoreApiError extends Error {
  readonly code: CoreApiErrorCode | 'NETWORK' | 'INVALID_RESPONSE'
  readonly status: number | null
  readonly requestId: string | null
  readonly pluginId: string | null
  readonly details: Record<string, unknown> | null

  constructor(init: {
    code: CoreApiErrorCode | 'NETWORK' | 'INVALID_RESPONSE'
    message: string
    status?: number | null
    requestId?: string | null
    pluginId?: string | null
    details?: Record<string, unknown> | null
  }) {
    super(init.message)
    this.name = 'CoreApiError'
    this.code = init.code
    this.status = init.status ?? null
    this.requestId = init.requestId ?? null
    this.pluginId = init.pluginId ?? null
    this.details = init.details ?? null
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/**
 * Strict parser of the common error body (arch. 10 §9). A body that is not
 * the common format (proxy HTML, truncated answer…) is a Core-side failure
 * and falls back to `INTERNAL`; so does an unknown code — the catalogue is
 * closed Core-side, the client only mirrors it.
 */
export function parseApiError(raw: unknown, status: number | null): CoreApiError {
  if (!isRecord(raw) || !isRecord(raw['error'])) {
    return new CoreApiError({
      code: 'INTERNAL',
      message: 'The Core returned an unparsable error body.',
      status,
    })
  }
  const body = raw['error'] as unknown as ApiErrorBody
  const code = CANONICAL_ERROR_CODES.includes(body.code as CoreApiErrorCode)
    ? (body.code as CoreApiErrorCode)
    : 'INTERNAL'
  return new CoreApiError({
    code,
    message: typeof body.message === 'string' ? body.message : 'Unspecified Core error.',
    status,
    requestId: typeof body.request_id === 'string' ? body.request_id : null,
    pluginId: typeof body.plugin_id === 'string' ? body.plugin_id : null,
    details: isRecord(body.details) ? body.details : null,
  })
}

/** Sources consumed by the install dialog (SEC-005 endpoints, 04-06). */
export interface InstallClient {
  installPreflight(archive: Blob): Promise<InstallPreflightReport>
  installArchive(archive: Blob): Promise<InstallOutcome>
}

export interface CoreAdminApiClientOptions {
  /** Loopback token source (OQ-05); requests without token get a 401. */
  tokenProvider: TokenProvider
  /** Base URL of the Core API; defaults to the same-origin `/api/core`. */
  baseUrl?: string
  fetchImpl?: FetchLike
}

/** Typed client of `/api/core/*` (prompt 04-04 §5). */
export class CoreAdminApiClient {
  private readonly baseUrl: string
  private readonly tokenProvider: TokenProvider
  private readonly fetchImpl: FetchLike

  constructor(options: CoreAdminApiClientOptions) {
    this.baseUrl = (options.baseUrl ?? coreApiBase()).replace(/\/+$/, '')
    this.tokenProvider = options.tokenProvider
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis)
  }

  /** `GET /api/core/plugins` — paginated list (arch. 10 §10). */
  async listPlugins(options?: { limit?: number; cursor?: string }): Promise<PluginListResponse> {
    const query = new URLSearchParams()
    if (options?.limit !== undefined) query.set('limit', String(options.limit))
    if (options?.cursor !== undefined) query.set('cursor', options.cursor)
    const suffix = query.size > 0 ? `?${query.toString()}` : ''
    return await this.getJson<PluginListResponse>(`${this.baseUrl}/plugins${suffix}`)
  }

  /** `GET /api/core/plugins/{id}` — detail with diagnostics and views. */
  async getPlugin(pluginId: string): Promise<PluginDetail> {
    return await this.getJson<PluginDetail>(
      `${this.baseUrl}/plugins/${encodeURIComponent(pluginId)}`,
    )
  }

  /** `GET /api/core/plugins/{id}/config` — masked config + revision + schema. */
  async getPluginConfig(
    pluginId: string,
    keys?: readonly string[],
  ): Promise<PluginConfigSnapshot> {
    const query = new URLSearchParams()
    for (const key of keys ?? []) query.append('keys', key)
    const suffix = query.size > 0 ? `?${query.toString()}` : ''
    return await this.getJson<PluginConfigSnapshot>(
      `${this.baseUrl}/plugins/${encodeURIComponent(pluginId)}/config${suffix}`,
    )
  }

  /** `PUT /api/core/plugins/{id}/config` — validated, atomic, revisioned save. */
  async updatePluginConfig(
    pluginId: string,
    patch: Record<string, unknown>,
    ifRevision: string,
  ): Promise<PluginConfigUpdateResult> {
    return await this.getJson<PluginConfigUpdateResult>(
      `${this.baseUrl}/plugins/${encodeURIComponent(pluginId)}/config`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ patch, if_revision: ifRevision }),
      },
    )
  }

  /** `POST …/activate` — asynchronous, returns the operation handle (LC-004). */  async activate(pluginId: string): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'activate')
  }

  /** `POST …/deactivate` — asynchronous, returns the operation handle. */
  async deactivate(pluginId: string): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'deactivate')
  }

  /** `POST …/stop` — asynchronous, returns the operation handle. */
  async stop(pluginId: string): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'stop')
  }

  /**
   * `POST …/resume` — asynchronous resume of a paused plugin (prompt 04-06,
   * UI 05 §2.2 « Reprendre »): returns the operation handle.
   */
  async resume(pluginId: string): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'resume')
  }

  /**
   * `POST …/purge-data` — irreversible purge of the data space **without**
   * uninstalling (LC-008/DATA-001, CONFIRM-002): requires the explicit
   * confirmation flag; the Core refuses the call without it.
   */
  async purgeData(pluginId: string): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'purge-data', { confirmed: true })
  }

  /**
   * `POST …/uninstall` — keeps the data space by default (LC-008);
   * `purge_data: true` requires `confirmed: true` (DATA-001).
   */
  async uninstall(pluginId: string, options?: UninstallOptions): Promise<ActionAccepted> {
    return await this.postAction(pluginId, 'uninstall', {
      purge_data: options?.purge_data ?? false,
      confirmed: options?.confirmed ?? false,
    })
  }

  /** `GET /api/core/health` — extended global health report. */
  async getHealth(): Promise<GlobalHealthReport> {
    return await this.getJson<GlobalHealthReport>(`${this.baseUrl}/health`)
  }

  /**
   * `GET /api/core/navigation` — read-only snapshot of the UiBridge
   * registry (03-02) + plugin states. Reconciliation source of a
   * (re)connecting client (DEC-T13, CUI-308) — prompt 04-08.
   */
  async getNavigationSnapshot(): Promise<NavigationSnapshot> {
    return await this.getJson<NavigationSnapshot>(`${this.baseUrl}/navigation`)
  }

  /** `GET /api/core/plugins/{id}/health` — plugin health + bounded history. */
  async getPluginHealth(pluginId: string): Promise<PluginHealthReport> {
    return await this.getJson<PluginHealthReport>(
      `${this.baseUrl}/plugins/${encodeURIComponent(pluginId)}/health`,
    )
  }

  /** `GET /api/core/health/incidents` — cross-plugin incidents, filterable. */
  async listHealthIncidents(filters?: {
    pluginId?: string
    severity?: string
    since?: string
    limit?: number
  }): Promise<HealthIncidentList> {
    const query = buildQuery({
      plugin_id: filters?.pluginId,
      severity: filters?.severity,
      since: filters?.since,
      limit: filters?.limit,
    })
    return await this.getJson<HealthIncidentList>(`${this.baseUrl}/health/incidents${query}`)
  }

  /** `GET /api/core/health/plugins` — health of every registered plugin. */
  async listHealthPlugins(): Promise<PluginHealthOverviewList> {
    return await this.getJson<PluginHealthOverviewList>(`${this.baseUrl}/health/plugins`)
  }

  // ------------------------------------------------ permissions (05-04) ---

  /**
   * `GET /api/core/permissions/grants` — every grant in every state
   * (CUI-801: a suspended or revoked grant is never removed).
   */
  async listGrants(filters?: {
    state?: string
    consumer?: string
    provider?: string
    capability?: string
  }): Promise<GrantListResponse> {
    return await this.getJson<GrantListResponse>(
      `${this.baseUrl}/permissions/grants${buildQuery(filters)}`,
    )
  }

  /**
   * `POST /api/core/permissions/grants` — the human decision of the modal
   * (CUI-803/806): the Core applies and journals it, never the UI.
   */
  async createGrant(input: GrantCreateInput): Promise<GrantMutationResponse> {
    return await this.getJson<GrantMutationResponse>(`${this.baseUrl}/permissions/grants`, {
      method: 'POST',
      body: JSON.stringify(input),
    })
  }

  /**
   * `POST /api/core/permissions/grants/{id}/revoke` — immediate (CUI-802,
   * PERM-005): the next invocation is denied Core-side.
   */
  async revokeGrant(grantId: string): Promise<GrantMutationResponse> {
    return await this.getJson<GrantMutationResponse>(
      `${this.baseUrl}/permissions/grants/${encodeURIComponent(grantId)}/revoke`,
      { method: 'POST' },
    )
  }

  /**
   * `GET /api/core/permissions/capabilities` — the active inventory of the
   * modal select (CAP-001: discovery, never an authorization).
   */
  async listPermissionCapabilities(): Promise<AdminCapabilityListResponse> {
    return await this.getJson<AdminCapabilityListResponse>(
      `${this.baseUrl}/permissions/capabilities`,
    )
  }

  /**
   * `GET /api/core/permissions/requests` — the access requests (05-03):
   * the pending ones feed the decision tab and the sidebar badge (CUI-304).
   */
  async listAccessRequests(filters?: {
    state?: string
    consumer?: string
  }): Promise<AccessRequestListResponse> {
    return await this.getJson<AccessRequestListResponse>(
      `${this.baseUrl}/permissions/requests${buildQuery(filters)}`,
    )
  }

  /** `POST …/requests/{id}/grant` — the granting branch of CUI-804. */
  async grantAccessRequest(
    requestId: string,
    options?: { dangerousConfirmed?: boolean },
  ): Promise<AccessRequestDecisionResponse> {
    const body: Record<string, unknown> = {}
    if (options?.dangerousConfirmed === true) body['dangerous_confirmed'] = true
    return await this.getJson<AccessRequestDecisionResponse>(
      `${this.baseUrl}/permissions/requests/${encodeURIComponent(requestId)}/grant`,
      { method: 'POST', ...(Object.keys(body).length > 0 ? { body: JSON.stringify(body) } : {}) },
    )
  }

  /** `POST …/requests/{id}/reject` — the refusal branch of CUI-804. */
  async rejectAccessRequest(requestId: string): Promise<AccessRequestDecisionResponse> {
    return await this.getJson<AccessRequestDecisionResponse>(
      `${this.baseUrl}/permissions/requests/${encodeURIComponent(requestId)}/reject`,
      { method: 'POST' },
    )
  }

  /**
   * `GET /api/core/permissions/check` — the no-cache consultation of the
   * PermissionManager (CUI-317/CUI-318): the UI masks, the Core revalidates.
   */
  async checkPermission(consumer: string, capability: string): Promise<PermissionCheck> {
    const query = buildQuery({ consumer, capability })
    return await this.getJson<PermissionCheck>(`${this.baseUrl}/permissions/check${query}`)
  }

  /**
   * `GET /api/core/permissions/audit` — the read-only authorization-domain
   * projection of the AuditLog (CUI-805/PERM-007).
   */
  async queryPermissionsAudit(filters?: {
    action?: string
    principal?: string
    limit?: number
  }): Promise<AuditListResponse> {
    return await this.getJson<AuditListResponse>(
      `${this.baseUrl}/permissions/audit${buildQuery(filters)}`,
    )
  }

  // ------------------------------------------------ capabilities (04-09) ---

  /** `GET /api/core/capabilities` — catalogue (discovery, no authorization). */
  async listCapabilities(filters?: {
    kind?: string
    provider?: string
    q?: string
  }): Promise<CapabilityCatalogResponse> {
    return await this.getJson<CapabilityCatalogResponse>(
      `${this.baseUrl}/capabilities${buildQuery(filters)}`,
    )
  }

  /** `GET /api/core/capabilities/{ref}` — detail (consumers + contract). */
  async getCapability(ref: string): Promise<CapabilityDetail> {
    return await this.getJson<CapabilityDetail>(
      `${this.baseUrl}/capabilities/${encodeURIComponent(ref)}`,
    )
  }

  // ------------------------------------------------------ tools (06-03) ---

  /**
   * `GET /api/core/tools` — the catalogue with the tool-specific contract
   * fields (CUI-601/602): discovery only, never an authorization.
   */
  async listTools(filters?: {
    provider?: string
    risk?: string
    status?: string
    q?: string
  }): Promise<ToolCatalogResponse> {
    return await this.getJson<ToolCatalogResponse>(
      `${this.baseUrl}/tools${buildQuery(filters)}`,
    )
  }

  /**
   * `GET /api/core/tools/{ref}` — detail with the « Accès par
   * consommateur » union (CUI-603). The reference is accepted with or
   * without `@major` (the CUI-312 route carries none).
   */
  async getTool(toolRef: string): Promise<ToolDetail> {
    return await this.getJson<ToolDetail>(
      `${this.baseUrl}/tools/${encodeURIComponent(toolRef)}`,
    )
  }

  /**
   * `GET /api/core/tools/recommendations` — the manifest `recommends.tools`
   * suggestions (CUI-506): a suggestion creates no right; the effective
   * activation is the human decision through the grants endpoints.
   */
  async listToolRecommendations(filters?: { plugin_id?: string }): Promise<ToolRecommendationsResponse> {
    return await this.getJson<ToolRecommendationsResponse>(
      `${this.baseUrl}/tools/recommendations${buildQuery(filters)}`,
    )
  }


  /**
   * `POST /api/core/plugins/install/preflight` — the SEC-005 report shown
   * **before** acceptance (CUI-505): pure inspection, nothing registered.
   */
  /**
   * `GET /api/core/logs` — read-only structured logs (ui 12, CUI-1201..1203).
   * Logs are diagnostic; the AuditLog is a separate surface (CUI-1205).
   */
  async listLogs(filters?: {
    level?: string[]
    source?: string[]
    q?: string
    since?: string
    until?: string
    limit?: number
    order?: 'desc' | 'asc'
  }): Promise<LogListResponse> {
    const query = new URLSearchParams()
    for (const value of filters?.level ?? []) query.append('level', value)
    for (const value of filters?.source ?? []) query.append('source', value)
    if (filters?.q) query.set('q', filters.q)
    if (filters?.since) query.set('since', filters.since)
    if (filters?.until) query.set('until', filters.until)
    if (filters?.limit !== undefined) query.set('limit', String(filters.limit))
    if (filters?.order) query.set('order', filters.order)
    const suffix = query.size > 0 ? `?${query.toString()}` : ''
    return await this.getJson<LogListResponse>(`${this.baseUrl}/logs${suffix}`)
  }

  /** `GET /api/core/logs/sources` — known log sources for the filter. */
  async listLogSources(): Promise<LogSourcesResponse> {
    return await this.getJson<LogSourcesResponse>(`${this.baseUrl}/logs/sources`)
  }

  // ------------------------------------------------ api gateway (07-03) ---

  /**
   * `GET /api/plugins` — the discovery inventory of the serving plugins and
   * their API surfaces (07-01, ARCH-004: discovery only, never an
   * authorization). The gateway namespace lives beside `/api/core`, not
   * under it, so the path is derived from the configured base URL.
   */
  async listPluginApis(): Promise<ApiInventoryResponse> {
    const root = this.baseUrl.replace(/\/api\/core$/, '/api')
    return await this.getJson<ApiInventoryResponse>(`${root}/plugins`)
  }

  /**
   * `GET /api/plugins/{id}/openapi.json` — the declared contracts of one
   * plugin (07-01, CAP-002/CUI-904: schemas only, never handler content).
   */
  async getPluginOpenApi(pluginId: string): Promise<Record<string, unknown>> {
    const root = this.baseUrl.replace(/\/api\/core$/, '/api')
    return await this.getJson<Record<string, unknown>>(
      `${root}/plugins/${encodeURIComponent(pluginId)}/openapi.json`,
    )
  }

  /** `GET /api/core/api-keys` — named keys, metadata only (07-02, ui 09 §6). */
  async listApiKeys(): Promise<ApiKeyListResponse> {
    return await this.getJson<ApiKeyListResponse>(`${this.baseUrl}/api-keys`)
  }

  /**
   * `POST /api/core/api-keys` — create one named key; the secret is
   * returned **once** and never again (CUI-905, 07-02).
   */
  async createApiKey(name: string): Promise<ApiKeyCreated> {
    return await this.getJson<ApiKeyCreated>(`${this.baseUrl}/api-keys`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    })
  }

  /** `POST /api/core/api-keys/{id}/revoke` — immediate revocation (07-02). */
  async revokeApiKey(keyId: string): Promise<ApiKey> {
    return await this.getJson<ApiKey>(
      `${this.baseUrl}/api-keys/${encodeURIComponent(keyId)}/revoke`,
      { method: 'POST' },
    )
  }

  // ------------------------------------------------------- mcp (08-03) ---

  /** `GET /api/core/mcp` — exposure, external sessions, clients, errors. */
  async getMcpOverview(): Promise<McpOverview> {
    return await this.getJson<McpOverview>(`${this.baseUrl}/mcp`)
  }

  /** `GET /api/core/mcp/exposure/{plugin}` — side-panel detail (ui 10 §3). */
  async getMcpExposureDetail(pluginId: string): Promise<McpExposureDetail> {
    return await this.getJson<McpExposureDetail>(
      `${this.baseUrl}/mcp/exposure/${encodeURIComponent(pluginId)}`,
    )
  }

  /** `POST …/mcp/sessions/{plugin}/{session}/stop` — confirmed stop (CUI-1004). */
  async stopMcpSession(pluginId: string, sessionId: string): Promise<McpSessionAction> {
    return await this.getJson<McpSessionAction>(
      `${this.baseUrl}/mcp/sessions/${encodeURIComponent(pluginId)}/${encodeURIComponent(
        sessionId,
      )}/stop`,
      { method: 'POST' },
    )
  }

  /** `POST …/mcp/sessions/{plugin}/{session}/reconnect` — confirmed reconnect. */
  async reconnectMcpSession(pluginId: string, sessionId: string): Promise<McpSessionAction> {
    return await this.getJson<McpSessionAction>(
      `${this.baseUrl}/mcp/sessions/${encodeURIComponent(pluginId)}/${encodeURIComponent(
        sessionId,
      )}/reconnect`,
      { method: 'POST' },
    )
  }

  /** `POST …/mcp/clients/{name}/revoke` — confirmed access revocation (OQ-05). */
  async revokeMcpClient(name: string): Promise<McpClientRevoke> {
    return await this.getJson<McpClientRevoke>(
      `${this.baseUrl}/mcp/clients/${encodeURIComponent(name)}/revoke`,
      { method: 'POST' },
    )
  }

  // ------------------------------------------------- notifications (09-03) ---

  /**
   * `GET /api/core/notifications` — paginated history with the filters of
   * CUI-1305 plus the live unread/critical counters.
   */
  async listNotifications(filters?: {
    category?: string | undefined
    level?: string | undefined
    priority?: string | undefined
    source?: string | undefined
    requestState?: string | undefined
    read?: boolean | undefined
    limit?: number | undefined
    cursor?: string | undefined
  }): Promise<NotificationListResponse> {
    const query = buildQuery({
      category: filters?.category,
      level: filters?.level,
      priority: filters?.priority,
      source: filters?.source,
      request_state: filters?.requestState,
      read: filters?.read === undefined ? undefined : String(filters.read),
      limit: filters?.limit,
      cursor: filters?.cursor,
    })
    return await this.getJson<NotificationListResponse>(`${this.baseUrl}/notifications${query}`)
  }

  /** `GET /api/core/notifications/counters` — bell badge (CUI-1303). */
  async getNotificationCounters(): Promise<NotificationCounters> {
    return await this.getJson<NotificationCounters>(`${this.baseUrl}/notifications/counters`)
  }

  /** `POST /api/core/notifications/read-all` — global mark-all-read. */
  async markAllNotificationsRead(): Promise<NotificationBulkReadResponse> {
    return await this.getJson<NotificationBulkReadResponse>(
      `${this.baseUrl}/notifications/read-all`,
      { method: 'POST' },
    )
  }

  /** `GET /api/core/notifications/{id}` — detail (persisted after any toast). */
  async getNotification(notificationId: string): Promise<AppNotification> {
    return await this.getJson<AppNotification>(
      `${this.baseUrl}/notifications/${encodeURIComponent(notificationId)}`,
    )
  }

  /** `POST /api/core/notifications/{id}/read` — idempotent single read. */
  async markNotificationRead(notificationId: string): Promise<NotificationReadResponse> {
    return await this.getJson<NotificationReadResponse>(
      `${this.baseUrl}/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST' },
    )
  }

  /** `GET /api/core/notifications/requests` — action requests by state. */
  async listActionRequests(filters?: {
    state?: string | undefined
    source?: string | undefined
    limit?: number | undefined
  }): Promise<ActionRequestListResponse> {
    return await this.getJson<ActionRequestListResponse>(
      `${this.baseUrl}/notifications/requests${buildQuery(filters)}`,
    )
  }

  /** `GET /api/core/notifications/requests/{id}` — lifecycle + resolved target. */
  async getActionRequest(requestId: string): Promise<ActionRequest> {
    return await this.getJson<ActionRequest>(
      `${this.baseUrl}/notifications/requests/${encodeURIComponent(requestId)}`,
    )
  }

  /**
   * `POST …/requests/{id}/respond` — the single human answer (CUI-1309).
   * The Core relays it to the emitter and never executes the action.
   */
  async respondActionRequest(
    requestId: string,
    actionId: string,
    decision: 'accepted' | 'rejected' = 'accepted',
  ): Promise<ActionRequestResponse> {
    return await this.getJson<ActionRequestResponse>(
      `${this.baseUrl}/notifications/requests/${encodeURIComponent(requestId)}/respond`,
      {
        method: 'POST',
        body: JSON.stringify({ action_id: actionId, decision, answered_by: 'user' }),
      },
    )
  }

  // ------------------------------------------------- settings (04-11) ---

  /** `GET /api/core/config` — effective configuration + schema defaults. */
  async getConfiguration(): Promise<ConfigurationSnapshot> {
    return await this.getJson<ConfigurationSnapshot>(`${this.baseUrl}/config`)
  }

  /** `PUT /api/core/config` — validated save (CFG-001/CFG-002). */
  async updateConfiguration(config: OrbitConfigPayload): Promise<ConfigurationUpdateResult> {
    return await this.getJson<ConfigurationUpdateResult>(`${this.baseUrl}/config`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    })
  }

  /** `GET /api/core/system/info` — versions and resolved directories. */
  async getSystemInfo(): Promise<SystemInfo> {
    return await this.getJson<SystemInfo>(`${this.baseUrl}/system/info`)
  }

  /** `POST /api/core/system/restart` — confirmed graceful restart. */
  async restartCore(): Promise<RestartResult> {
    return await this.getJson<RestartResult>(`${this.baseUrl}/system/restart`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmed: true }),
    })
  }

  /** `POST /api/core/system/check-updates` — honest v1 update status. */
  async checkUpdates(): Promise<UpdateCheckResult> {
    return await this.getJson<UpdateCheckResult>(`${this.baseUrl}/system/check-updates`, {
      method: 'POST',
    })
  }

  async installPreflight(archive: Blob): Promise<InstallPreflightReport> {
    return await this.sendArchive<InstallPreflightReport>('/plugins/install/preflight', archive)
  }

  /**
   * `POST /api/core/plugins/install` — accepted installation through the
   * same pipeline as a folder drop (DEC-V21). A blocked installation
   * (RT-005) surfaces as a `CoreApiError` carrying the explicit report.
   */
  async installArchive(archive: Blob): Promise<InstallOutcome> {
    return await this.sendArchive<InstallOutcome>('/plugins/install', archive)
  }

  private async postAction(
    pluginId: string,
    operation: string,
    body?: Record<string, unknown>,
  ): Promise<ActionAccepted> {
    const init: FetchInit = { method: 'POST' }
    if (body !== undefined) init.body = JSON.stringify(body)
    return await this.getJson<ActionAccepted>(
      `${this.baseUrl}/plugins/${encodeURIComponent(pluginId)}/${operation}`,
      init,
    )
  }

  private async sendArchive<T>(path: string, archive: Blob): Promise<T> {
    if (archive.size > MAX_ARCHIVE_BYTES) {
      throw new CoreApiError({
        code: 'VALIDATION_FAILED',
        message: 'The plugin archive exceeds the 64 MiB cap (SEC-005).',
      })
    }
    const headers = new Headers()
    headers.set('Content-Type', 'application/zip')
    headers.set('Accept', 'application/json')
    // Token priority: explicit provider > token pasted in the UI >
    // desktop-shell injection (13-02, OQ-05).
    const token = (await this.tokenProvider()) || uiTokenProvider() || coreToken()
    if (token !== null && token !== '') {
      headers.set('Authorization', `Bearer ${token}`)
    }
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method: 'POST',
        body: archive,
        headers,
      })
    } catch {
      throw new CoreApiError({ code: 'NETWORK', message: 'The Core is unreachable.' })
    }
    if (!response.ok) {
      throw await this.errorFrom(response)
    }
    try {
      return await response.json()
    } catch {
      throw new CoreApiError({
        code: 'INVALID_RESPONSE',
        message: 'The Core returned a malformed JSON payload.',
        status: response.status,
        requestId: response.headers.get('X-Request-Id'),
      })
    }
  }

  private async getJson<T>(url: string, init?: FetchInit): Promise<T> {
    const response = await this.send(url, init)
    if (!response.ok) {
      throw await this.errorFrom(response)
    }
    let payload: unknown
    try {
      payload = await response.json()
    } catch {
      throw new CoreApiError({
        code: 'INVALID_RESPONSE',
        message: 'The Core returned a malformed JSON payload.',
        status: response.status,
        requestId: response.headers.get('X-Request-Id'),
      })
    }
    return payload as T
  }

  private async errorFrom(response: Response): Promise<CoreApiError> {
    // A 401 means the token is missing or wrong: the shell shows the
    // authentication banner instead of leaving an empty page (API-AUTH-001).
    if (response.status === 401) markAuthRejected()
    let raw: unknown = null
    try {
      raw = await response.json()
    } catch {
      // A non-JSON error body is still normalised below (API-ERR-002).
    }
    const error = parseApiError(raw, response.status)
    if (error.requestId === null) {
      return new CoreApiError({
        code: error.code,
        message: error.message,
        status: response.status,
        requestId: response.headers.get('X-Request-Id'),
        pluginId: error.pluginId,
        details: error.details,
      })
    }
    return error
  }

  private async send(url: string, init?: FetchInit): Promise<Response> {
    const headers = new Headers(init?.headers)
    headers.set('Accept', 'application/json')
    // A JSON body needs its content type or FastAPI refuses to parse it
    // (422): stamped once here for every POST/PUT of the client (found by
    // the 06-03 E2E — the 05-04 grant call was the first body POST ever
    // exercised through the real stack).
    if (init?.body !== undefined && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json')
    }
    // Token priority: explicit provider > token pasted in the UI >
    // desktop-shell injection (13-02, OQ-05).
    const token = (await this.tokenProvider()) || uiTokenProvider() || coreToken()
    if (token !== null && token !== '') {
      headers.set('Authorization', `Bearer ${token}`)
    }
    try {
      return await this.fetchImpl(url, { ...init, headers })
    } catch {
      // Network failure: typed, never a raw exception (CUI-202).
      throw new CoreApiError({ code: 'NETWORK', message: 'The Core is unreachable.' })
    }
  }
}
