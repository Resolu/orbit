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

import {
  CANONICAL_ERROR_CODES,
  type ActionAccepted,
  type ApiErrorBody,
  type CoreApiErrorCode,
  type GlobalHealthReport,
  type InstallOutcome,
  type InstallPreflightReport,
  type NavigationSnapshot,
  type PluginDetail,
  type PluginHealthReport,
  type PluginListResponse,
  type UninstallOptions,
} from '@/types/core-api'

export const CORE_API_BASE = '/api/core'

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
    this.baseUrl = (options.baseUrl ?? CORE_API_BASE).replace(/\/+$/, '')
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

  /** `POST …/activate` — asynchronous, returns the operation handle (LC-004). */
  async activate(pluginId: string): Promise<ActionAccepted> {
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

  /**
   * `POST /api/core/plugins/install/preflight` — the SEC-005 report shown
   * **before** acceptance (CUI-505): pure inspection, nothing registered.
   */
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
    const token = await this.tokenProvider()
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
    const token = await this.tokenProvider()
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
