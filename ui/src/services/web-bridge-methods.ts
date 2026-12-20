/**
 * Service methods of the `orbit.ui.bridge/1` parent side (prompt 15-05,
 * 15-01 §6.4/§6.5/§6.6/§6.7).
 *
 * The iframe content is never trusted: every method validates the closed
 * schema of its parameters before any side effect, is available only when the
 * manifest declared its capability (enforced by {@link WebBridge} through the
 * capability → method mapping), when this Host registered a handler for it,
 * and when the underlying service grants it (permission checked at call time,
 * never cached).
 *
 * Nothing of the Host crosses the bridge except the documented projection:
 * no loopback token, no cookie, no DOM, no store. Notifications always carry a
 * source injected here (`plugin:<id>`), never one supplied by the plugin.
 */

import { translate } from '@/i18n'
import { coreToken } from '@/services/api-base'
import { effectiveToken, markAuthRejected, uiTokenProvider } from '@/services/auth-token'
import { copyText } from '@/services/clipboard'
import { CoreApiError, parseApiError } from '@/services/core-api'
import {
  BridgeError,
  type BridgeMethodHandlerEntry,
} from '@/services/web-bridge'
import {
  isJsonValue,
  isPlainObject,
  serializedByteLength,
} from '@/services/web-bridge-protocol'
import { pluginsApiBase } from '@/services/web-session'
import type { PluginView } from '@/types/navigation'

/** Hard bounds of the bridge services (15-01 §6.4/§6.6). */
export const BRIDGE_SERVICE_LIMITS = Object.freeze({
  maxSubscriptions: 8,
  maxEventBytes: 16 * 1024,
  maxEventsPerSecond: 64,
  maxToastPerWindow: 5,
  toastWindowMs: 10_000,
  maxApiBodyBytes: 64 * 1024,
  maxApiResponseBytes: 256 * 1024,
  maxApiQueryKeys: 16,
  maxApiHeaderKeys: 8,
  maxConfigPatchBytes: 32 * 1024,
  maxConfigPatchKeys: 32,
  maxConfigKeys: 32,
  maxActionArgsBytes: 16 * 1024,
  maxActionArgsKeys: 16,
  maxClipboardLength: 4_096,
})

/** Per-method timeout of the contract (15-01 §6.6); `null` = human decision. */
export const BRIDGE_METHOD_TIMEOUTS: Readonly<Record<string, number | null>> = Object.freeze({
  navigate: 5_000,
  'notify.toast': 5_000,
  'notify.push': 5_000,
  'dialog.confirm': null,
  'events.subscribe': 5_000,
  'events.unsubscribe': 5_000,
  'action.invoke': 30_000,
  'api.request': 30_000,
  'config.get': 5_000,
  'config.save': 10_000,
  'clipboard.write': 2_000,
})

const TOAST_LEVELS = ['info', 'success', 'warning', 'error'] as const
const API_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'] as const
const API_HEADER_WHITELIST = ['content-type', 'accept', 'if-none-match', 'x-requested-with']
const SENSITIVE_KEYS = new Set(['token', 'secret', 'password', 'authorization', 'cookie', 'api_key'])
const MAX_EVENT_DEPTH = 12
const MAX_EVENT_ENTRIES = 256

export type ToastLevel = (typeof TOAST_LEVELS)[number]

/** One event relayed from the Host WebSocket to the iframe. */
export interface BridgeEvent {
  type: string
  payload: unknown
}

/** Configuration service seam of 15-10 (absent until it is delivered). */
export interface BridgeConfigApi {
  get(
    pluginId: string,
    keys?: readonly string[],
  ): Promise<{ config: Record<string, unknown>; revision: string }>
  save(
    pluginId: string,
    patch: Record<string, unknown>,
    ifRevision: string,
  ): Promise<{ saved: true; revision: string; config: Record<string, unknown> }>
}

export interface BridgeActionRequest {
  pluginId: string
  viewId: string
  action: string
  invocationId: string
  args: Record<string, unknown>
}

export interface BridgeActionResponse {
  status: string
  payload?: unknown
}

export interface BridgeApiRequest {
  method: (typeof API_METHODS)[number]
  path: string
  query: Record<string, string>
  headers: Record<string, string>
  body?: unknown
}

export interface BridgeApiResponse {
  status: number
  headers: Record<string, string>
  body: unknown
  truncated: boolean
}

/**
 * Everything a method needs from the Host. Every external effect is a
 * function so the table is tested without any real store, dialog or network.
 */
export interface BridgeMethodDependencies {
  pluginId: string
  /** Qualified view id of the session (`<plugin-id>.<view-id>`). */
  viewId: string
  sessionId: string
  /** Registered views of the navigation registry (read-only snapshot). */
  views: () => readonly PluginView[]
  /** Plugin state as known by the navigation registry. */
  pluginState: (pluginId: string) => string
  /** Internal navigation of the Host router (already authorized target). */
  navigate: (route: string) => void
  /** No-cache permission decision of the Core. Must reject on failure. */
  checkPermission: (consumer: string, capability: string) => Promise<boolean>
  showToast: (input: { level: ToastLevel; message: string; durationMs?: number }) => number
  pushNotification?: (input: {
    pluginId: string
    title: string
    body: string
    level?: ToastLevel
    category?: string
  }) => Promise<{ notification_id: string }> | { notification_id: string }
  /** Host-rendered confirmation (DsConfirmationDialog); resolves false on cancel. */
  confirm: (input: {
    title: string
    message: string
    confirmLabel: string
    cancelLabel?: string
    danger?: boolean
  }) => Promise<boolean>
  /** Subscribe to the Host event stream; returns the unsubscribe handle. */
  subscribeEvents: (listener: (event: BridgeEvent) => void) => () => void
  /** Send a notice to the iframe (the bridge already validated the session). */
  sendNotice: (method: string, params: Record<string, unknown>) => void
  writeClipboard?: (text: string) => Promise<boolean>
  configApi?: BridgeConfigApi | null
  actionInvoker?: (request: BridgeActionRequest) => Promise<BridgeActionResponse>
  apiClient?: (request: BridgeApiRequest) => Promise<BridgeApiResponse>
  fetchImpl?: typeof fetch
  tokenProvider?: () => string | null
  now?: () => number
  idFactory?: () => string
  /** Safe refusal journal (plugin, view, method, reason; never params). */
  logRefusal?: (entry: {
    pluginId: string
    viewId: string
    method: string
    reason: string
  }) => void
}

/** One dispatched method with its authorization metadata. */
export interface BridgeMethodDefinition {
  method: string
  capability: string | null
  permission: string | null
  timeoutMs: number | null
  serialized: boolean
  allowedFor: (pluginId: string, viewId: string) => boolean
  handle: (params: Record<string, unknown>) => Promise<Record<string, unknown>>
}

export interface BridgeMethodTable {
  methods: ReadonlyMap<string, BridgeMethodDefinition>
  entries: Record<string, BridgeMethodHandlerEntry>
  dispose(): void
}

// ------------------------------------------------------------------ validation ---

function invalid(reason: string): never {
  throw new BridgeError('BRIDGE_INVALID_PARAMS', reason, false)
}

function onlyKeys(params: Record<string, unknown>, allowed: readonly string[]): void {
  for (const key of Object.keys(params)) {
    if (!allowed.includes(key)) invalid(`unknown parameter ${key}`)
  }
}

function boundedString(
  value: unknown,
  name: string,
  min: number,
  max: number,
): string {
  if (typeof value !== 'string' || value.length < min || value.length > max) {
    invalid(`${name} is invalid`)
  }
  return value
}

function optionalString(value: unknown, name: string, min: number, max: number): string | undefined {
  if (value === undefined) return undefined
  return boundedString(value, name, min, max)
}

function enumValue<T extends string>(
  value: unknown,
  name: string,
  allowed: readonly T[],
): T {
  if (typeof value !== 'string' || !allowed.includes(value as T)) invalid(`${name} is invalid`)
  return value as T
}

function optionalEnum<T extends string>(
  value: unknown,
  name: string,
  allowed: readonly T[],
): T | undefined {
  if (value === undefined) return undefined
  return enumValue(value, name, allowed)
}

function optionalBoolean(value: unknown, name: string): boolean | undefined {
  if (value === undefined) return undefined
  if (typeof value !== 'boolean') invalid(`${name} is invalid`)
  return value
}

function stringMap(
  value: unknown,
  name: string,
  maxKeys: number,
  maxValueLength: number,
): Record<string, string> {
  if (value === undefined) return {}
  if (!isPlainObject(value)) invalid(`${name} is not an object`)
  const entries = Object.entries(value)
  if (entries.length > maxKeys) invalid(`${name} has too many keys`)
  const result: Record<string, string> = {}
  for (const [key, entry] of entries) {
    if (key.length === 0 || key.length > 64) invalid(`${name} has an invalid key`)
    if (typeof entry !== 'string' || entry.length > maxValueLength) {
      invalid(`${name}.${key} is invalid`)
    }
    result[key] = entry
  }
  return result
}

function boundedJson(value: unknown, name: string, maxBytes: number): unknown {
  if (!isJsonValue(value)) invalid(`${name} is not bounded JSON`)
  if (serializedByteLength(value) > maxBytes) invalid(`${name} is too large`)
  return value
}

function boundedObject(
  value: unknown,
  name: string,
  maxBytes: number,
  maxKeys: number,
): Record<string, unknown> {
  if (!isPlainObject(value)) invalid(`${name} is not an object`)
  if (Object.keys(value).length > maxKeys) invalid(`${name} has too many keys`)
  boundedJson(value, name, maxBytes)
  return value
}

function optionalStringArray(
  value: unknown,
  name: string,
  maxItems: number,
  maxLength: number,
): string[] | undefined {
  if (value === undefined) return undefined
  if (!Array.isArray(value) || value.length > maxItems) invalid(`${name} is invalid`)
  return value.map((entry, index) => boundedString(entry, `${name}[${index}]`, 1, maxLength))
}

// ------------------------------------------------------------------ helpers ---

function defaultId(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') return globalThis.crypto.randomUUID()
  const hex = '0123456789abcdef'
  let value = ''
  for (let index = 0; index < 32; index += 1) {
    value += hex[Math.floor(Math.random() * 16)]
  }
  return `${value.slice(0, 8)}-${value.slice(8, 12)}-4${value.slice(13, 16)}-a${value.slice(
    17,
    20,
  )}-${value.slice(20)}`
}

function redact(value: unknown, depth = 0): unknown {
  if (depth > MAX_EVENT_DEPTH) return '[truncated]'
  if (Array.isArray(value)) {
    return value.slice(0, MAX_EVENT_ENTRIES).map((entry) => redact(entry, depth + 1))
  }
  if (isPlainObject(value)) {
    const result: Record<string, unknown> = {}
    for (const [key, entry] of Object.entries(value).slice(0, MAX_EVENT_ENTRIES)) {
      result[key] = SENSITIVE_KEYS.has(key.toLowerCase()) ? '[redacted]' : redact(entry, depth + 1)
    }
    return result
  }
  if (typeof value === 'string' && value.length > 4_096) return `${value.slice(0, 4_096)}…`
  if (typeof value === 'number' && !Number.isFinite(value)) return null
  return value
}

/** Redacted, 16 KiB-bounded event payload (15-01 §6.4). */
export function boundEventData(payload: unknown): Record<string, unknown> {
  const data = redact(payload)
  if (serializedByteLength(data) <= BRIDGE_SERVICE_LIMITS.maxEventBytes) {
    return isPlainObject(data) ? data : { value: data }
  }
  return { truncated: true }
}

/**
 * The plugin namespace pattern accepted by `events.subscribe`.
 *
 * `event.<id>.*` (the form named by the prompt) and `event.<id>.<name>.*`
 * are accepted; the plugin id is escaped as a literal. Returns the matching
 * prefix (trailing `*` removed) or `null`.
 */
export function parseEventPattern(pattern: string, pluginId: string): string | null {
  if (pattern.length > 128) return null
  const escaped = pluginId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const simple = new RegExp(`^(?:event|plugin)\\.${escaped}\\.\\*$`)
  const named = new RegExp(`^(?:event|plugin)\\.${escaped}\\.[A-Za-z0-9_-]+\\.\\*$`)
  if (!simple.test(pattern) && !named.test(pattern)) return null
  return pattern.slice(0, -1)
}

/**
 * Validate the relative API path of `api.request` (15-01 §6.4):
 * `/` + segments `[A-Za-z0-9._~-]+`, no `..`, no `//`, no percent sign.
 */
export function isValidPluginApiPath(path: string): boolean {
  if (path.length < 1 || path.length > 512) return false
  if (!path.startsWith('/')) return false
  if (path.includes('..') || path.includes('//') || path.includes('%')) return false
  for (const char of path) {
    const code = char.charCodeAt(0)
    if (code < 0x20 || code === 0x7f || char === '\\' || char === ':') return false
  }
  for (const segment of path.split('/')) {
    if (segment === '.') return false
  }
  return /^\/(?:[A-Za-z0-9._~-]+\/?)*$/.test(path)
}

// -------------------------------------------------------------------- table ---

/**
 * Build the dispatch table of the v1 bridge services for one web-view session.
 *
 * `entries` is what {@link WebBridge} consumes as `handlers`; `methods` keeps
 * the authorization metadata for tests and diagnostics. `dispose()` closes
 * event subscriptions and resolves every pending dialog with `false`.
 */
export function createBridgeMethodTable(deps: BridgeMethodDependencies): BridgeMethodTable {
  const now = deps.now ?? (() => Date.now())
  const idFactory = deps.idFactory ?? defaultId
  const tokenProvider =
    deps.tokenProvider ??
    (() => effectiveToken() ?? uiTokenProvider() ?? coreToken() ?? null)
  const fetchImpl = deps.fetchImpl ?? globalThis.fetch.bind(globalThis)
  const writeClipboard =
    deps.writeClipboard ?? ((text: string) => copyText(text))

  const methods = new Map<string, BridgeMethodDefinition>()
  const entries: Record<string, BridgeMethodHandlerEntry> = {}

  // ------------------------------------------------------------ identity ---
  const isOwnSession = (pluginId: string, viewId: string): boolean =>
    pluginId === deps.pluginId &&
    (viewId === deps.viewId || viewId === deps.viewId.split('.').slice(1).join('.'))

  function logRefusal(method: string, reason: string): void {
    deps.logRefusal?.({
      pluginId: deps.pluginId,
      viewId: deps.viewId,
      method,
      reason,
    })
  }

  function define(
    method: string,
    options: {
      capability?: string | null
      permission?: string | null
      serialized?: boolean
      allowedFor?: (pluginId: string, viewId: string) => boolean
    },
    handle: (params: Record<string, unknown>) => Promise<Record<string, unknown>>,
  ): void {
    const definition: BridgeMethodDefinition = {
      method,
      capability: options.capability ?? null,
      permission: options.permission ?? null,
      timeoutMs: BRIDGE_METHOD_TIMEOUTS[method] ?? 5_000,
      serialized: options.serialized ?? false,
      allowedFor: options.allowedFor ?? isOwnSession,
      handle: async (params) => {
        if (!definition.allowedFor(deps.pluginId, deps.viewId)) {
          logRefusal(method, 'session-scope')
          throw new BridgeError('PERMISSION_DENIED', 'Not permitted.', false)
        }
        try {
          return await handle(params)
        } catch (error) {
          if (error instanceof BridgeError) logRefusal(method, error.code)
          throw error
        }
      },
    }
    methods.set(method, definition)
    entries[method] = {
      handle: definition.handle,
      timeoutMs: definition.timeoutMs,
      serialized: definition.serialized,
    }
  }

  // ---------------------------------------------------------- navigate ---
  function resolveView(reference: string): PluginView | null {
    for (const view of deps.views()) {
      if (view.viewId === reference) return view
      if (view.route === reference) return view
    }
    if (!reference.includes('.')) {
      const qualified = `${deps.pluginId}.${reference}`
      return deps.views().find((view) => view.viewId === qualified) ?? null
    }
    return null
  }

  define('navigate', { capability: 'navigate', serialized: true }, async (params) => {
    onlyKeys(params, ['view_id', 'query'])
    const reference = boundedString(params['view_id'], 'view_id', 1, 192)
    if (!/^[A-Za-z0-9._~/-]+$/.test(reference)) invalid('view_id is invalid')
    const query = stringMap(params['query'], 'query', 8, 128)
    const target = resolveView(reference)
    if (target === null || target.pluginId !== deps.pluginId) {
      throw new BridgeError('NOT_FOUND', 'No such view for this plugin.', false)
    }
    if (deps.pluginState(target.pluginId) !== 'active') {
      throw new BridgeError('NOT_FOUND', 'The target view is not available.', false)
    }
    if (target.permission !== null) {
      const allowed = await deps.checkPermission('user', target.permission)
      if (!allowed) {
        throw new BridgeError('PERMISSION_DENIED', 'Not permitted.', false)
      }
    }
    const search = new URLSearchParams(query).toString()
    deps.navigate(search.length > 0 ? `${target.route}?${search}` : target.route)
    return { navigated: true }
  })

  // ------------------------------------------------------- notifications ---
  let toastWindowStart = now()
  let toastCount = 0

  function takeToastSlot(): boolean {
    const current = now()
    if (current - toastWindowStart >= BRIDGE_SERVICE_LIMITS.toastWindowMs) {
      toastWindowStart = current
      toastCount = 0
    }
    if (toastCount >= BRIDGE_SERVICE_LIMITS.maxToastPerWindow) return false
    toastCount += 1
    return true
  }

  define('notify.toast', { capability: 'notify' }, async (params) => {
    onlyKeys(params, ['level', 'message', 'duration_ms'])
    const level = enumValue(params['level'], 'level', TOAST_LEVELS)
    const message = boundedString(params['message'], 'message', 1, 512)
    let durationMs: number | undefined
    if (params['duration_ms'] !== undefined) {
      const value = params['duration_ms']
      if (
        typeof value !== 'number' ||
        !Number.isInteger(value) ||
        value < 2_000 ||
        value > 15_000
      ) {
        invalid('duration_ms is invalid')
      }
      durationMs = value
    }
    if (!takeToastSlot()) {
      throw new BridgeError('RATE_LIMITED', 'Too many toasts; retry later.', true)
    }
    deps.showToast({ level, message, ...(durationMs !== undefined ? { durationMs } : {}) })
    return { shown: true }
  })

  define('notify.push', { capability: 'notify' }, async (params) => {
    onlyKeys(params, ['title', 'body', 'category', 'level'])
    const title = boundedString(params['title'], 'title', 1, 120)
    const body = params['body'] === undefined ? '' : boundedString(params['body'], 'body', 0, 2_048)
    const category =
      params['category'] === undefined
        ? undefined
        : enumValue(params['category'], 'category', ['informative'] as const)
    const level = optionalEnum(params['level'], 'level', TOAST_LEVELS)
    if (deps.pushNotification === undefined) {
      throw new BridgeError(
        'CAPABILITY_UNAVAILABLE',
        'The notification service is not available in this Host.',
        true,
      )
    }
    const result = await deps.pushNotification({
      pluginId: deps.pluginId,
      title,
      body,
      ...(level !== undefined ? { level } : {}),
      ...(category !== undefined ? { category } : {}),
    })
    return { notification_id: result.notification_id }
  })

  // ---------------------------------------------------------- dialogs ---
  const pendingDialogs = new Set<(confirmed: boolean) => void>()

  define('dialog.confirm', { capability: 'dialogs', serialized: true }, async (params) => {
    onlyKeys(params, ['title', 'message', 'confirm_label', 'cancel_label', 'danger'])
    const title = boundedString(params['title'], 'title', 1, 120)
    const message = boundedString(params['message'], 'message', 1, 2_000)
    const confirmLabel = boundedString(params['confirm_label'], 'confirm_label', 1, 40)
    const cancelLabel = optionalString(params['cancel_label'], 'cancel_label', 1, 40)
    const danger = optionalBoolean(params['danger'], 'danger')
    const confirmed = await new Promise<boolean>((resolve) => {
      const settle = (value: boolean): void => {
        pendingDialogs.delete(settle)
        resolve(value)
      }
      pendingDialogs.add(settle)
      Promise.resolve(
        deps.confirm({
          title,
          message,
          confirmLabel,
          ...(cancelLabel !== undefined ? { cancelLabel } : {}),
          ...(danger !== undefined ? { danger } : {}),
        }),
      ).then(settle, () => settle(false))
    })
    return { confirmed }
  })

  // ----------------------------------------------------------- events ---
  interface Subscription {
    id: string
    prefix: string
    pattern: string
  }

  const subscriptions = new Map<string, Subscription>()
  let unsubscribeEvents: (() => void) | null = null
  let subscriptionSequence = 0
  let eventTokens: number = BRIDGE_SERVICE_LIMITS.maxEventsPerSecond
  let eventTokensAt = now()
  let droppedEvents = 0
  let droppedNoticeAt = Number.NEGATIVE_INFINITY

  function takeEventToken(): boolean {
    const current = now()
    const elapsed = Math.max(0, current - eventTokensAt) / 1_000
    eventTokensAt = current
    eventTokens = Math.min(
      BRIDGE_SERVICE_LIMITS.maxEventsPerSecond,
      eventTokens + elapsed * BRIDGE_SERVICE_LIMITS.maxEventsPerSecond,
    )
    if (eventTokens < 1) return false
    eventTokens -= 1
    return true
  }

  function flushDropped(): void {
    if (droppedEvents === 0) return
    const current = now()
    if (current - droppedNoticeAt < 1_000) return
    droppedNoticeAt = current
    const count = droppedEvents
    droppedEvents = 0
    deps.sendNotice('events.dropped', { count })
  }

  function onBridgeEvent(event: BridgeEvent): void {
    for (const subscription of subscriptions.values()) {
      if (!event.type.startsWith(subscription.prefix)) continue
      if (!takeEventToken()) {
        droppedEvents += 1
        continue
      }
      deps.sendNotice('event', {
        subscription_id: subscription.id,
        type: event.type,
        data: boundEventData(event.payload),
      })
    }
    flushDropped()
  }

  function ensureEvents(): void {
    if (unsubscribeEvents !== null) return
    unsubscribeEvents = deps.subscribeEvents(onBridgeEvent)
  }

  define('events.subscribe', { capability: 'events' }, async (params) => {
    onlyKeys(params, ['pattern'])
    const pattern = boundedString(params['pattern'], 'pattern', 1, 128)
    const prefix = parseEventPattern(pattern, deps.pluginId)
    if (prefix === null) {
      throw new BridgeError(
        'BRIDGE_INVALID_PARAMS',
        'Only this plugin event namespace can be subscribed.',
        false,
      )
    }
    if (subscriptions.size >= BRIDGE_SERVICE_LIMITS.maxSubscriptions) {
      throw new BridgeError('RATE_LIMITED', 'Too many subscriptions.', true, {
        reason: 'subscription-limit',
      })
    }
    ensureEvents()
    subscriptionSequence += 1
    const id = `sub_${String(subscriptionSequence)}`
    subscriptions.set(id, { id, prefix, pattern })
    return { subscription_id: id }
  })

  define('events.unsubscribe', { capability: 'events' }, async (params) => {
    onlyKeys(params, ['subscription_id'])
    const id = boundedString(params['subscription_id'], 'subscription_id', 1, 64)
    if (!subscriptions.delete(id)) {
      throw new BridgeError('NOT_FOUND', 'Unknown subscription.', false)
    }
    return { unsubscribed: true }
  })

  // ---------------------------------------------------------- actions ---
  define('action.invoke', { capability: 'actions', permission: 'view-action' }, async (params) => {
    onlyKeys(params, ['action', 'args'])
    const action = boundedString(params['action'], 'action', 1, 64)
    if (!/^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(action)) invalid('action is invalid')
    const args =
      params['args'] === undefined
        ? {}
        : boundedObject(
            params['args'],
            'args',
            BRIDGE_SERVICE_LIMITS.maxActionArgsBytes,
            BRIDGE_SERVICE_LIMITS.maxActionArgsKeys,
          )
    const invocationId = idFactory()
    if (invocationId.length !== 36) {
      throw new BridgeError('INTERNAL', 'The invocation id is invalid.', false)
    }
    let response: BridgeActionResponse
    try {
      response = await (deps.actionInvoker ?? defaultActionInvoker)({
        pluginId: deps.pluginId,
        viewId: deps.viewId,
        action,
        invocationId,
        args,
      })
    } catch (error) {
      throw mapServiceError(error)
    }
    return {
      status: response.status === 'ok' || response.status === 'completed' ? 'ok' : 'error',
      ...(response.payload !== undefined ? { payload: boundedJson(response.payload, 'payload', 64 * 1024) } : {}),
    }
  })

  // --------------------------------------------------------------- api ---
  define('api.request', { capability: 'api' }, async (params) => {
    onlyKeys(params, ['method', 'path', 'query', 'body', 'headers'])
    const method = enumValue(params['method'], 'method', API_METHODS)
    const path = boundedString(params['path'], 'path', 1, 512)
    if (!isValidPluginApiPath(path)) invalid('path is not a relative plugin API path')
    const query = stringMap(
      params['query'],
      'query',
      BRIDGE_SERVICE_LIMITS.maxApiQueryKeys,
      256,
    )
    const headers = stringMap(
      params['headers'],
      'headers',
      BRIDGE_SERVICE_LIMITS.maxApiHeaderKeys,
      256,
    )
    for (const [key, value] of Object.entries(headers)) {
      if (!API_HEADER_WHITELIST.includes(key.toLowerCase())) invalid(`header ${key} is not allowed`)
      if (/[\r\n]/.test(value)) invalid(`header ${key} is invalid`)
    }
    const body =
      params['body'] === undefined
        ? undefined
        : boundedJson(params['body'], 'body', BRIDGE_SERVICE_LIMITS.maxApiBodyBytes)
    try {
      return (await (deps.apiClient ?? defaultApiClient)({
        method,
        path,
        query,
        headers,
        ...(body !== undefined ? { body } : {}),
      })) as unknown as Record<string, unknown>
    } catch (error) {
      throw mapServiceError(error)
    }
  })

  // ------------------------------------------------------------ config ---
  define('config.get', { capability: 'config.read' }, async (params) => {
    onlyKeys(params, ['keys'])
    const keys = optionalStringArray(
      params['keys'],
      'keys',
      BRIDGE_SERVICE_LIMITS.maxConfigKeys,
      256,
    )
    for (const key of keys ?? []) {
      if (key.split('.').length > 8) invalid('keys has too many segments')
    }
    if (deps.configApi === undefined || deps.configApi === null) {
      throw new BridgeError(
        'CAPABILITY_UNAVAILABLE',
        'The plugin configuration service is not available in this Host.',
        true,
      )
    }
    try {
      return { ...(await deps.configApi.get(deps.pluginId, keys)) }
    } catch (error) {
      throw mapServiceError(error)
    }
  })

  define('config.save', { capability: 'config.write', permission: 'config:write' }, async (params) => {
    onlyKeys(params, ['patch', 'if_revision'])
    const patch = boundedObject(
      params['patch'],
      'patch',
      BRIDGE_SERVICE_LIMITS.maxConfigPatchBytes,
      BRIDGE_SERVICE_LIMITS.maxConfigPatchKeys,
    )
    const ifRevision = boundedString(params['if_revision'], 'if_revision', 64, 64)
    if (!/^[0-9a-f]{64}$/.test(ifRevision)) invalid('if_revision is not a sha256 hex digest')
    if (deps.configApi === undefined || deps.configApi === null) {
      throw new BridgeError(
        'CAPABILITY_UNAVAILABLE',
        'The plugin configuration service is not available in this Host.',
        true,
      )
    }
    const allowed = await deps.checkPermission(
      `plugin:${deps.pluginId}`,
      `config:write:${deps.pluginId}`,
    )
    if (!allowed) {
      throw new BridgeError('PERMISSION_DENIED', 'Not permitted.', false)
    }
    try {
      return { ...(await deps.configApi.save(deps.pluginId, patch, ifRevision)) }
    } catch (error) {
      throw mapServiceError(error)
    }
  })

  // --------------------------------------------------------- clipboard ---
  define('clipboard.write', { capability: 'clipboard' }, async (params) => {
    onlyKeys(params, ['text'])
    const text = boundedString(
      params['text'],
      'text',
      1,
      BRIDGE_SERVICE_LIMITS.maxClipboardLength,
    )
    const written = await writeClipboard(text)
    if (!written) {
      throw new BridgeError('PERMISSION_DENIED', 'The clipboard write was refused.', false, {
        reason: 'user-activation-required',
      })
    }
    deps.showToast({ level: 'success', message: translate('bridge.clipboard.copied') })
    return { written: true }
  })

  // ---------------------------------------------------------- defaults ---
  async function defaultActionInvoker(request: BridgeActionRequest): Promise<BridgeActionResponse> {
    const url = `${pluginsApiBase().replace(/\/+$/, '')}/${encodeURIComponent(
      request.pluginId,
    )}/ui/invoke`
    const headers = new Headers({ Accept: 'application/json', 'Content-Type': 'application/json' })
    const token = tokenProvider()
    if (token !== null && token !== '') headers.set('Authorization', `Bearer ${token}`)
    let response: Response
    try {
      response = await fetchImpl(url, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          view_id: request.viewId,
          action: request.action,
          invocation_id: request.invocationId,
          args: request.args,
        }),
      })
    } catch {
      throw new BridgeError('INTERNAL', 'The Core is unreachable.', true)
    }
    if (!response.ok) {
      if (response.status === 401) markAuthRejected()
      let raw: unknown = null
      try {
        raw = await response.json()
      } catch {
        // A non-JSON error body is mapped by status below.
      }
      throw parseApiError(raw, response.status)
    }
    let payload: Record<string, unknown> = {}
    try {
      const parsed: unknown = await response.json()
      if (isPlainObject(parsed)) payload = parsed
    } catch {
      throw new BridgeError('INTERNAL', 'The Core returned a malformed answer.', true)
    }
    return {
      status: typeof payload['status'] === 'string' ? payload['status'] : 'completed',
      ...(payload['payload'] !== undefined ? { payload: payload['payload'] } : {}),
    }
  }

  async function defaultApiClient(request: BridgeApiRequest): Promise<BridgeApiResponse> {
    const base = pluginsApiBase().replace(/\/+$/, '')
    const search = new URLSearchParams(request.query).toString()
    const url = `${base}/${encodeURIComponent(deps.pluginId)}${request.path}${
      search.length > 0 ? `?${search}` : ''
    }`
    const headers = new Headers({ Accept: 'application/json' })
    for (const [key, value] of Object.entries(request.headers)) headers.set(key, value)
    const token = tokenProvider()
    if (token !== null && token !== '') headers.set('Authorization', `Bearer ${token}`)
    let body: string | undefined
    if (request.body !== undefined) {
      if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
      body = JSON.stringify(request.body)
    }
    let response: Response
    try {
      response = await fetchImpl(url, {
        method: request.method,
        headers,
        ...(body !== undefined ? { body } : {}),
      })
    } catch {
      throw new BridgeError('INTERNAL', 'The Core is unreachable.', true)
    }
    if (response.status === 401) markAuthRejected()
    const contentType = response.headers.get('content-type') ?? ''
    let text = ''
    try {
      text = await response.text()
    } catch {
      text = ''
    }
    let truncated = text.length > BRIDGE_SERVICE_LIMITS.maxApiResponseBytes
    const bounded = truncated
      ? text.slice(0, BRIDGE_SERVICE_LIMITS.maxApiResponseBytes)
      : text
    let parsed: unknown = null
    if (bounded.length > 0 && contentType.includes('json')) {
      try {
        parsed = JSON.parse(bounded)
      } catch {
        parsed = null
        truncated = true
      }
    } else if (bounded.length > 0) {
      truncated = true
    }
    return {
      status: response.status,
      headers: { 'content-type': contentType },
      body: parsed,
      truncated,
    }
  }

  return {
    methods,
    entries,
    dispose(): void {
      unsubscribeEvents?.()
      unsubscribeEvents = null
      subscriptions.clear()
      for (const settle of [...pendingDialogs]) settle(false)
      pendingDialogs.clear()
    },
  }
}

/** Map a Core/HTTP failure to a canonical bridge error, without leaking details. */
export function mapServiceError(error: unknown): BridgeError {
  if (error instanceof BridgeError) return error
  if (error instanceof CoreApiError) {
    const code = error.code
    switch (code) {
      case 'PERMISSION_DENIED':
      case 'NOT_FOUND':
      case 'VALIDATION_FAILED':
        return new BridgeError(code, 'The Core refused the request.', false)
      case 'CAPABILITY_UNAVAILABLE':
      case 'PLUGIN_ERROR':
      case 'TIMEOUT':
      case 'RATE_LIMITED':
        return new BridgeError(code, 'The Core refused the request.', true)
      case 'NETWORK':
        return new BridgeError('INTERNAL', 'The Core is unreachable.', true)
      default:
        return new BridgeError('INTERNAL', 'The Core request failed.', true)
    }
  }
  return new BridgeError('PLUGIN_ERROR', 'The plugin service failed.', true)
}
