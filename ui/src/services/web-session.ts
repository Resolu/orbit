/**
 * HTTP client of the web-view session routes (15-01 §5.4, prompt 15-04).
 *
 * The Host is the only holder of the loopback token: it opens, renews and
 * closes the asset session, then puts the **ticket** (never the token) in the
 * iframe URL. The ticket is an asset-read capability of one plugin view; it is
 * kept in memory only and never logged (WEB-ASSET-006).
 *
 * Routes (all under `/api/plugins`, authenticated by the loopback token):
 * - `POST   …/ui/views/{view_id}/web-session`
 * - `POST   …/ui/views/{view_id}/web-session/{session_id}/renew`
 * - `DELETE …/ui/views/{view_id}/web-session/{session_id}`
 */

import { coreApiBase } from '@/services/api-base'
import { effectiveToken, markAuthRejected } from '@/services/auth-token'

/** One open asset session, as returned once by the Core. */
export interface WebSession {
  sessionId: string
  /** Opaque 43-character capability; memory only, never logged. */
  ticket: string
  expiresAt: string
  renewAfterSeconds: number
  entryPath: string
  bridgeVersion: string
  /**
   * Bridge capabilities declared by the view manifest (15-05, 15-01 §6.4):
   * discovery only, every call is revalidated. Empty for an old Core.
   */
  bridgeCapabilities: string[]
}

export type WebSessionErrorCode =
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'RATE_LIMITED'
  | 'HTTP'
  | 'NETWORK'
  | 'INVALID_RESPONSE'

export class WebSessionError extends Error {
  readonly code: WebSessionErrorCode
  readonly status: number | null
  readonly reason: string | null

  constructor(
    code: WebSessionErrorCode,
    message: string,
    status: number | null = null,
    reason: string | null = null,
  ) {
    super(message)
    this.name = 'WebSessionError'
    this.code = code
    this.status = status
    this.reason = reason
  }
}

export type WebSessionFetchLike = typeof fetch

export interface WebSessionApiOptions {
  /** Base of the plugin routes; defaults to the Core `/api/plugins` namespace. */
  baseUrl?: string
  fetchImpl?: WebSessionFetchLike
  /** Loopback token provider (UI token > desktop injection by default). */
  tokenProvider?: () => string | null
}

export interface WebSessionApi {
  create(pluginId: string, viewId: string): Promise<WebSession>
  renew(pluginId: string, viewId: string, sessionId: string): Promise<{ expiresAt: string }>
  close(pluginId: string, viewId: string, sessionId: string): Promise<void>
}

/** Core `/api/plugins` base derived from the administration API location. */
export function pluginsApiBase(): string {
  const core = coreApiBase().replace(/\/+$/, '')
  const suffix = '/api/core'
  if (core.endsWith(suffix)) return `${core.slice(0, -suffix.length)}/api/plugins`
  if (/^https?:\/\//.test(core)) return `${new URL(core).origin}/api/plugins`
  return '/api/plugins'
}

function mapStatus(status: number): WebSessionErrorCode {
  if (status === 401) return 'UNAUTHENTICATED'
  if (status === 403) return 'FORBIDDEN'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  if (status === 429) return 'RATE_LIMITED'
  return 'HTTP'
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function readReason(payload: unknown): string | null {
  if (!isRecord(payload)) return null
  const details = payload['details']
  if (isRecord(details) && typeof details['reason'] === 'string') return details['reason']
  return null
}

/** Closed, bounded capability list of the view (unknown entries dropped). */
function readCapabilities(raw: unknown): string[] {
  if (!Array.isArray(raw)) return []
  const result: string[] = []
  for (const entry of raw) {
    if (typeof entry !== 'string' || !/^[a-z][a-z0-9._-]{0,31}$/.test(entry)) continue
    if (!result.includes(entry)) result.push(entry)
  }
  return result.slice(0, 16)
}

function requireString(payload: Record<string, unknown>, key: string): string {
  const value = payload[key]
  if (typeof value !== 'string' || value.length === 0) {
    throw new WebSessionError('INVALID_RESPONSE', `The web session answer lacks ${key}.`)
  }
  return value
}

export class HttpWebSessionApi implements WebSessionApi {
  private readonly baseUrl: string
  private readonly fetchImpl: WebSessionFetchLike
  private readonly tokenProvider: () => string | null

  constructor(options: WebSessionApiOptions = {}) {
    this.baseUrl = (options.baseUrl ?? pluginsApiBase()).replace(/\/+$/, '')
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis)
    this.tokenProvider = options.tokenProvider ?? effectiveToken
  }

  async create(pluginId: string, viewId: string): Promise<WebSession> {
    const payload = await this.send(
      `${this.viewUrl(pluginId, viewId)}/web-session`,
      'POST',
    )
    if (!isRecord(payload)) {
      throw new WebSessionError('INVALID_RESPONSE', 'The web session is not a JSON object.')
    }
    const renewAfter = payload['renew_after_seconds']
    if (typeof renewAfter !== 'number' || !Number.isFinite(renewAfter) || renewAfter <= 0) {
      throw new WebSessionError('INVALID_RESPONSE', 'The web session lacks a renewal delay.')
    }
    return {
      sessionId: requireString(payload, 'session_id'),
      ticket: requireString(payload, 'ticket'),
      expiresAt: requireString(payload, 'expires_at'),
      renewAfterSeconds: renewAfter,
      entryPath: requireString(payload, 'entry_path'),
      bridgeVersion: requireString(payload, 'bridge_version'),
      bridgeCapabilities: readCapabilities(payload['bridge']),
    }
  }

  async renew(
    pluginId: string,
    viewId: string,
    sessionId: string,
  ): Promise<{ expiresAt: string }> {
    const payload = await this.send(
      `${this.viewUrl(pluginId, viewId)}/web-session/${encodeURIComponent(sessionId)}/renew`,
      'POST',
    )
    if (!isRecord(payload)) {
      throw new WebSessionError('INVALID_RESPONSE', 'The renewal is not a JSON object.')
    }
    return { expiresAt: requireString(payload, 'expires_at') }
  }

  async close(pluginId: string, viewId: string, sessionId: string): Promise<void> {
    await this.send(
      `${this.viewUrl(pluginId, viewId)}/web-session/${encodeURIComponent(sessionId)}`,
      'DELETE',
    )
  }

  private viewUrl(pluginId: string, viewId: string): string {
    const local = viewId.startsWith(`${pluginId}.`) ? viewId.slice(pluginId.length + 1) : viewId
    return `${this.baseUrl}/${encodeURIComponent(pluginId)}/ui/views/${encodeURIComponent(local)}`
  }

  private async send(url: string, method: 'POST' | 'DELETE'): Promise<unknown> {
    const headers = new Headers({ Accept: 'application/json' })
    const token = this.tokenProvider()
    if (token !== null && token !== '') headers.set('Authorization', `Bearer ${token}`)
    let body: string | undefined
    if (method === 'POST') {
      headers.set('Content-Type', 'application/json')
      body = '{}'
    }
    let response: Response
    try {
      response = await this.fetchImpl(url, {
        method,
        headers,
        ...(body !== undefined ? { body } : {}),
      })
    } catch {
      throw new WebSessionError('NETWORK', 'The Core is unreachable.')
    }
    if (!response.ok) {
      const code = mapStatus(response.status)
      if (code === 'UNAUTHENTICATED') markAuthRejected()
      let payload: unknown = null
      try {
        payload = await response.json()
      } catch {
        // A non-JSON error body is still mapped by status.
      }
      // The server message is never forwarded verbatim: no path, no secret.
      throw new WebSessionError(
        code,
        `The web session request was refused (HTTP ${String(response.status)}).`,
        response.status,
        readReason(payload),
      )
    }
    if (response.status === 204) return null
    try {
      return await response.json()
    } catch {
      throw new WebSessionError(
        'INVALID_RESPONSE',
        'The Core returned a malformed JSON payload.',
        response.status,
      )
    }
  }
}
