/**
 * HTTP client of the plugin-view contract (03-06 §5.2, prompt 04-07).
 *
 * The descriptor is the source of truth: it is fetched by GET before every
 * mount and after every targeted-refresh event (idempotent, no hidden
 * state). All failures — network, HTTP or malformed payload — surface as a
 * typed {@link ViewDescriptorError}; no raw exception crosses to the view
 * (CUI-202, API-ERR-002 spirit).
 */

import type { ViewI18nCatalog } from '@/services/view-i18n'

export type ViewDescriptorErrorCode = 'NETWORK' | 'HTTP' | 'INVALID_RESPONSE'

export class ViewDescriptorError extends Error {
  readonly code: ViewDescriptorErrorCode
  readonly status: number | null

  constructor(code: ViewDescriptorErrorCode, message: string, status: number | null = null) {
    super(message)
    this.name = 'ViewDescriptorError'
    this.code = code
    this.status = status
  }
}

/** Canonical error carried by a failed invocation (arch. 10 §9). */
export interface ViewInvokeError {
  code: string
  message: string
  plugin_id?: string
  request_id?: string
  details?: Record<string, unknown>
}

/**
 * Response of `POST /api/plugins/{id}/ui/invoke` (03-06 §5.2, 15-06 §5.3).
 *
 * `status` is `completed` with an optional `payload`, or `failed` with a
 * masked canonical `error` (never a stack, a path or a raw plugin exception).
 */
export interface ViewInvokeResponse {
  invocation_id: string
  status: 'completed' | 'failed' | string
  payload?: unknown
  error?: ViewInvokeError
}

export interface ViewInvokeRequest {
  view_id: string
  action: string
  invocation_id: string
  args?: Record<string, unknown>
}

/** Fetch seam (injection for tests). */
export type ViewFetchLike = typeof fetch

export interface ViewDescriptorApiOptions {
  baseUrl?: string
  fetchImpl?: ViewFetchLike
}

export interface ViewDescriptorApi {
  /** `GET /api/plugins/{pluginId}/ui/views/{viewId}/descriptor` — source of truth. */
  getDescriptor(pluginId: string, viewId: string): Promise<unknown>
  /** `GET /api/plugins/{pluginId}/ui/i18n/{locale}` — plugin catalogue (data only). */
  getI18nCatalog(pluginId: string, locale: string): Promise<ViewI18nCatalog>
  /** `POST /api/plugins/{pluginId}/ui/invoke` — handler/ui_service dispatch by the Core. */
  invoke(pluginId: string, request: ViewInvokeRequest): Promise<ViewInvokeResponse>
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/**
 * Local view id carried by the URL segment of the plugin-view routes.
 *
 * The Core keys its descriptor registry by the fully qualified
 * `<plugin-id>.<view-id>` but the URL segment carries the **local** view id
 * (contract of `core/api/plugin_ui_routes.py`). Idempotent: an already
 * local id passes through unchanged.
 */
export function toLocalViewId(pluginId: string, viewId: string): string {
  const prefix = `${pluginId}.`
  return viewId.startsWith(prefix) ? viewId.slice(prefix.length) : viewId
}

export class HttpViewDescriptorApi implements ViewDescriptorApi {
  private readonly baseUrl: string
  private readonly fetchImpl: ViewFetchLike

  constructor(options: ViewDescriptorApiOptions = {}) {
    this.baseUrl = (options.baseUrl ?? '/api/plugins').replace(/\/+$/, '')
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis)
  }

  async getDescriptor(pluginId: string, viewId: string): Promise<unknown> {
    return await this.getJson(
      `${this.baseUrl}/${encodeURIComponent(pluginId)}/ui/views/${encodeURIComponent(toLocalViewId(pluginId, viewId))}/descriptor`,
    )
  }

  async getI18nCatalog(pluginId: string, locale: string): Promise<ViewI18nCatalog> {
    const payload = await this.getJson(
      `${this.baseUrl}/${encodeURIComponent(pluginId)}/ui/i18n/${encodeURIComponent(locale)}`,
    )
    if (!isRecord(payload)) {
      throw new ViewDescriptorError(
        'INVALID_RESPONSE',
        'The plugin i18n catalogue is not a JSON object.',
      )
    }
    const catalog: Record<string, string> = {}
    for (const [key, value] of Object.entries(payload)) {
      if (typeof value === 'string') catalog[key] = value
    }
    return catalog
  }

  async invoke(pluginId: string, request: ViewInvokeRequest): Promise<ViewInvokeResponse> {
    return await this.postJson(`${this.baseUrl}/${encodeURIComponent(pluginId)}/ui/invoke`, request)
  }

  private async getJson(url: string): Promise<unknown> {
    let response: Response
    try {
      response = await this.fetchImpl(url, { method: 'GET' })
    } catch {
      throw new ViewDescriptorError('NETWORK', 'The Core is unreachable.')
    }
    if (!response.ok) {
      throw new ViewDescriptorError(
        'HTTP',
        `The Core refused the request (HTTP ${String(response.status)}).`,
        response.status,
      )
    }
    try {
      return await response.json()
    } catch {
      throw new ViewDescriptorError(
        'INVALID_RESPONSE',
        'The Core returned a malformed JSON payload.',
        response.status,
      )
    }
  }

  private async postJson(url: string, body: unknown): Promise<ViewInvokeResponse> {
    let response: Response
    try {
      response = await this.fetchImpl(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
    } catch {
      throw new ViewDescriptorError('NETWORK', 'The Core is unreachable.')
    }
    if (!response.ok) {
      throw new ViewDescriptorError(
        'HTTP',
        `The Core refused the invocation (HTTP ${String(response.status)}).`,
        response.status,
      )
    }
    try {
      return (await response.json()) as ViewInvokeResponse
    } catch {
      throw new ViewDescriptorError(
        'INVALID_RESPONSE',
        'The Core returned a malformed JSON payload.',
        response.status,
      )
    }
  }
}
