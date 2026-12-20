/**
 * Parent side of the `orbit.ui.bridge/1` transport (15-01 §6, prompt 15-04).
 *
 * The Host is the trusted side: this class performs the `nonce` handshake
 * (BRIDGE-002), moves every later exchange to a private `MessageChannel`,
 * validates every message, enforces the size/rate/pending limits
 * (BRIDGE-004/005/006) and owns the session lifecycle (BRIDGE-007).
 *
 * It never executes or evaluates plugin content: only JSON-shaped data crosses
 * the boundary, and nothing is read from the iframe before validation.
 *
 * The service methods of the bridge (navigation, notifications, dialogs…)
 * arrive with 15-05; 15-04 answers the base methods `ui.ready`, `theme.get`
 * and the `ui.resize` notice.
 */

import {
  BASE_BRIDGE_METHODS,
  BRIDGE_ERROR_CODE_PATTERN,
  BRIDGE_LIMITS,
  BRIDGE_METHOD_PATTERN,
  BRIDGE_NONCE_PATTERN,
  BRIDGE_PROTOCOL,
  BRIDGE_VERSION,
  CAPABILITY_METHODS,
  MAX_MESSAGE_BYTES,
  MAX_PENDING_REQUESTS,
  MAX_REQUESTS_PER_SECOND,
  MAX_REQUEST_BURST,
  MAX_VIOLATIONS,
  UI_RESIZE_MAX_HEIGHT,
  UI_RESIZE_MIN_HEIGHT,
  UI_RESIZE_MIN_INTERVAL_MS,
  UI_RESIZE_MIN_STEP,
  VIOLATION_WINDOW_MS,
  BRIDGE_ID_PATTERN,
  parseBridgeMessage,
  serializedByteLength,
  validateHello,
  validateMethodParams,
  type BridgeChannelLike,
  type BridgeErrorPayload,
  type BridgeNoticeMessage,
  type BridgePortLike,
  type BridgeRequestMessage,
  type BridgeResponseMessage,
} from './web-bridge-protocol'

/** Minimal window surface used by the handshake (injectable in tests). */
export interface BridgeWindowLike {
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void
}

/** Minimal iframe window surface used as the handshake target. */
export interface BridgeTargetLike {
  postMessage(message: unknown, targetOrigin: string, transfer?: unknown[]): void
}

export interface ThemeToken {
  name: string
  css_var: string
  value: string
}

/** Contract of 15-01 §7.3, also used by `theme.changed`. */
export interface ThemeSnapshot {
  mode: string
  density: string
  reduced_motion: boolean
  contrast: string
  tokens: ThemeToken[]
}

export interface ThemeSnapshotOptions {
  root?: HTMLElement | null
  matchMedia?: ((query: string) => { matches: boolean }) | null
}

const THEME_TOKEN_PREFIX = '--orbit-'
const THEME_MAX_TOKENS = 256
const THEME_MAX_VALUE_LENGTH = 128

function discoverThemeTokenNames(root: HTMLElement): string[] {
  const names = new Set<string>()
  const collect = (name: string): void => {
    if (name.startsWith(THEME_TOKEN_PREFIX) && name.length <= THEME_MAX_VALUE_LENGTH) {
      names.add(name)
    }
  }
  for (let index = 0; index < root.style.length; index += 1) {
    const name = root.style.item(index)
    if (name !== '') collect(name)
  }
  if (typeof document === 'undefined' || names.size >= THEME_MAX_TOKENS) {
    return [...names].slice(0, THEME_MAX_TOKENS)
  }
  const visit = (rules: CSSRuleList, depth: number): void => {
    if (depth > 4 || names.size >= THEME_MAX_TOKENS) return
    for (let index = 0; index < rules.length; index += 1) {
      const rule = rules[index]
      if (rule === undefined) continue
      if ('style' in rule && rule.style instanceof CSSStyleDeclaration) {
        for (let property = 0; property < rule.style.length; property += 1) {
          const name = rule.style.item(property)
          if (name !== '') collect(name)
        }
      }
      if ('cssRules' in rule) {
        try {
          visit((rule as CSSGroupingRule).cssRules, depth + 1)
        } catch {
          // A cross-origin or unsupported rule is skipped, never fatal.
        }
      }
    }
  }
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      visit(sheet.cssRules, 0)
    } catch {
      // Cross-origin stylesheet: its custom properties stay unknown.
    }
  }
  return [...names].slice(0, THEME_MAX_TOKENS)
}

/**
 * Current Host theme as the plugin sees it (15-01 §7.3).
 *
 * The base token sheet is already served inside the iframe; this snapshot
 * carries the *live* values so a plugin canvas or a colour computation can
 * follow the user's preferences. Token discovery is bounded and best effort.
 */
export function readThemeSnapshot(options: ThemeSnapshotOptions = {}): ThemeSnapshot {
  const root =
    options.root ??
    (typeof document !== 'undefined' ? document.documentElement : null)
  const matchMedia =
    options.matchMedia === undefined
      ? typeof globalThis.matchMedia === 'function'
        ? globalThis.matchMedia.bind(globalThis)
        : null
      : options.matchMedia
  const reducedMotion =
    matchMedia?.('(prefers-reduced-motion: reduce)').matches === true ||
    root?.getAttribute('data-reduced-motion') === 'true'
  if (root === null) {
    return {
      mode: 'dark',
      density: 'default',
      reduced_motion: reducedMotion,
      contrast: 'normal',
      tokens: [],
    }
  }
  const tokens: ThemeToken[] = []
  const computed = typeof getComputedStyle === 'function' ? getComputedStyle(root) : null
  if (computed !== null) {
    for (const cssVar of discoverThemeTokenNames(root)) {
      const value = computed.getPropertyValue(cssVar).trim()
      if (value.length === 0 || value.length > THEME_MAX_VALUE_LENGTH) continue
      tokens.push({
        name: cssVar.slice(THEME_TOKEN_PREFIX.length).replaceAll('-', '.'),
        css_var: cssVar,
        value,
      })
      if (tokens.length >= THEME_MAX_TOKENS) break
    }
  }
  return {
    mode: root.getAttribute('data-theme') ?? 'dark',
    density: root.getAttribute('data-density') ?? 'default',
    reduced_motion: reducedMotion,
    contrast: root.getAttribute('data-contrast') ?? 'normal',
    tokens,
  }
}

export interface BridgeSessionContext {
  session_id: string
  plugin_id: string
  view_id: string
  locale: string
}

export interface UiReadyResult {
  session_id: string
  plugin_id: string
  view_id: string
  bridge_version: string
  locale: string
  theme: ThemeSnapshot
  capabilities: string[]
  limits: {
    max_message_bytes: number
    max_requests_per_second: number
    max_pending_requests: number
  }
}

export type BridgeMethodHandler = (
  params: Record<string, unknown>,
) => Record<string, unknown> | Promise<Record<string, unknown>>

/**
 * One service method registered on the bridge (15-05).
 *
 * - `timeoutMs` bounds the handler (per-method contractual timeout of
 *   15-01 §6.6); `null` means no automatic timeout (a human dialog).
 * - `serialized` puts the requests of this method in a single queue: the
 *   next one only starts when the previous answered (dialogs, navigation).
 */
export interface BridgeMethodHandlerEntry {
  handle: BridgeMethodHandler
  timeoutMs?: number | null
  serialized?: boolean
}

export type BridgeMethodRegistration = BridgeMethodHandler | BridgeMethodHandlerEntry

export interface WebBridgeOptions {
  /** 128-bit value carried by the iframe fragment, never sent to the Core. */
  nonce: string
  /** The `contentWindow` of *this* iframe (never another frame). */
  target: () => BridgeTargetLike | null
  session: BridgeSessionContext
  theme: () => ThemeSnapshot
  capabilities?: readonly string[]
  handlers?: Readonly<Record<string, BridgeMethodRegistration>>
  onReady?: (info: UiReadyResult) => void
  onResize?: (height: number) => void
  onViolation?: (error: BridgeErrorPayload) => void
  onClose?: (reason: string) => void
  window?: BridgeWindowLike
  channelFactory?: () => BridgeChannelLike
  now?: () => number
  setTimeout?: (handler: () => void, timeout: number) => unknown
  clearTimeout?: (handle: unknown) => void
  idFactory?: () => string
}

/** Surface the Host component depends on (a fake is used in component tests). */
export interface WebBridgeHandle {
  start(): void
  resetHandshake(nonce?: string): void
  notify(method: string, params?: Record<string, unknown>): boolean
  request(
    method: string,
    params?: Record<string, unknown>,
    options?: { timeoutMs?: number | null },
  ): Promise<Record<string, unknown>>
  dispose(reason?: string): void
  readonly connected: boolean
}

export class BridgeError extends Error {
  readonly code: string
  readonly retryable: boolean
  readonly details: Record<string, unknown>

  constructor(code: string, message: string, retryable = false, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'BridgeError'
    this.code = code
    this.retryable = retryable
    this.details = details
  }
}

export interface WebBridgeStats {
  malformedMessages: number
  duplicateRequests: number
  orphanResponses: number
  violations: number
  rateLimited: number
  ignoredMessages: number
}

interface PendingRequest {
  resolve(result: Record<string, unknown>): void
  reject(error: BridgeError): void
  timer: unknown
}

function defaultId(): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
  const bytes = new Uint8Array(16)
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes)
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256)
    }
  }
  let id = ''
  for (const byte of bytes) id += alphabet[byte % alphabet.length]
  return id
}

export class WebBridge implements WebBridgeHandle {
  private currentNonce: string
  private readonly target: () => BridgeTargetLike | null
  private readonly session: BridgeSessionContext
  private readonly theme: () => ThemeSnapshot
  private readonly capabilities: readonly string[]
  private readonly handlers: Readonly<Record<string, BridgeMethodRegistration>>
  /** One FIFO per serialized method (dialog.confirm, navigate). */
  private readonly methodQueues = new Map<string, Promise<void>>()
  private readonly onReady: ((info: UiReadyResult) => void) | undefined
  private readonly onResize: ((height: number) => void) | undefined
  private readonly onViolation: ((error: BridgeErrorPayload) => void) | undefined
  private readonly onClose: ((reason: string) => void) | undefined
  private readonly window: BridgeWindowLike
  private readonly channelFactory: () => BridgeChannelLike
  private readonly now: () => number
  private readonly setTimer: (handler: () => void, timeout: number) => unknown
  private readonly clearTimer: (handle: unknown) => void
  private readonly idFactory: () => string

  private port: BridgePortLike | null = null
  private started = false
  private disposed = false
  private readyResult: UiReadyResult | null = null
  private readonly pending = new Map<string, PendingRequest>()
  private readonly seenRequestIds = new Set<string>()
  private readonly seenRequestOrder: string[] = []
  private readonly declaredMethods = new Set<string>()
  private readonly stats: WebBridgeStats = {
    malformedMessages: 0,
    duplicateRequests: 0,
    orphanResponses: 0,
    violations: 0,
    rateLimited: 0,
    ignoredMessages: 0,
  }
  private violationsAt: number[] = []
  private tokens = MAX_REQUEST_BURST
  private lastRefillAt = 0
  private lastResizeAt = Number.NEGATIVE_INFINITY
  private lastResizeHeight = 0

  constructor(options: WebBridgeOptions) {
    if (!BRIDGE_NONCE_PATTERN.test(options.nonce)) {
      throw new BridgeError('BRIDGE_PROTOCOL_VIOLATION', 'The handshake nonce is invalid.')
    }
    this.currentNonce = options.nonce
    this.target = options.target
    this.session = options.session
    this.theme = options.theme
    this.capabilities = options.capabilities ?? []
    this.handlers = options.handlers ?? {}
    this.onReady = options.onReady
    this.onResize = options.onResize
    this.onViolation = options.onViolation
    this.onClose = options.onClose
    this.window = options.window ?? (globalThis.window as unknown as BridgeWindowLike)
    this.channelFactory =
      options.channelFactory ??
      (() => {
        const channel = new MessageChannel()
        return {
          port1: channel.port1 as unknown as BridgePortLike,
          port2: channel.port2 as unknown as BridgePortLike,
        }
      })
    this.now = options.now ?? (() => Date.now())
    this.setTimer =
      options.setTimeout ??
      ((handler, timeout) => globalThis.setTimeout(handler, timeout) as unknown)
    this.clearTimer =
      options.clearTimeout ?? ((handle) => globalThis.clearTimeout(handle as ReturnType<typeof setTimeout>))
    this.idFactory = options.idFactory ?? defaultId
    this.lastRefillAt = this.now()
    for (const method of BASE_BRIDGE_METHODS) this.declaredMethods.add(method)
    for (const capability of this.capabilities) {
      for (const method of CAPABILITY_METHODS[capability] ?? []) this.declaredMethods.add(method)
    }
  }

  get connected(): boolean {
    return this.port !== null && !this.disposed
  }

  get statistics(): WebBridgeStats {
    return { ...this.stats }
  }

  /** Arm the window listener: only a valid `hello` of this iframe is accepted. */
  start(): void {
    if (this.started || this.disposed) return
    this.window.addEventListener('message', this.onWindowMessage)
    this.started = true
  }

  /**
   * Re-arm the handshake after an iframe `load`: the previous document (and its
   * port) is gone, so the old port is closed and a new hello is awaited.
   * The nonce of the current URL fragment stays valid unless a new one is given.
   */
  resetHandshake(nonce?: string): void {
    if (this.disposed) return
    this.closePort()
    if (nonce !== undefined) {
      this.currentNonce = nonce
    }
    if (!this.started) {
      this.start()
    } else {
      this.window.addEventListener('message', this.onWindowMessage)
    }
  }

  private readonly onWindowMessage = (event: MessageEvent): void => {
    if (this.disposed || this.port !== null) return
    const target = this.target()
    if (target === null) return
    // BRIDGE-002: only this iframe's window. `event.origin` is "null" for an
    // opaque origin and is deliberately NOT used as an acceptance criterion.
    if ((event.source as unknown) !== target) return
    const hello = validateHello(event.data)
    if (!hello.ok) return
    if (hello.value.nonce !== this.currentNonce) return
    this.accept(hello.value.nonce)
  }

  private accept(nonce: string): void {
    const target = this.target()
    if (target === null) return
    const channel = this.channelFactory()
    this.port = channel.port1
    this.port.addEventListener('message', this.onPortMessage)
    this.port.start?.()
    try {
      target.postMessage({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce }, '*', [
        channel.port2,
      ])
    } catch {
      this.closePort()
      return
    }
    // BRIDGE-002: after `accept`, messages on `window` are ignored.
    this.window.removeEventListener('message', this.onWindowMessage)
    this.started = false
  }

  private readonly onPortMessage = (event: MessageEvent): void => {
    if (this.disposed) return
    this.receive(event.data)
  }

  private receive(raw: unknown): void {
    if (serializedByteLength(raw) > MAX_MESSAGE_BYTES) {
      this.recordViolation('BRIDGE_MESSAGE_TOO_LARGE', 'The bridge message exceeds 64 KiB.')
      return
    }
    const parsed = parseBridgeMessage(raw)
    if (parsed.kind === 'invalid') {
      this.stats.malformedMessages += 1
      this.recordViolation('BRIDGE_PROTOCOL_VIOLATION', parsed.reason)
      return
    }
    if (parsed.kind === 'request') {
      this.handleRequest(parsed.message)
      return
    }
    if (parsed.kind === 'notice') {
      this.handleNotice(parsed.message)
      return
    }
    this.handleResponse(parsed.message)
  }

  private handleRequest(request: BridgeRequestMessage): void {
    if (!this.takeToken()) {
      this.stats.rateLimited += 1
      this.respondError(
        request.id,
        'BRIDGE_RATE_LIMITED',
        'Too many bridge requests; retry after a backoff.',
        true,
      )
      this.recordViolation('BRIDGE_RATE_LIMITED', 'The request rate limit was exceeded.')
      return
    }
    if (this.seenRequestIds.has(request.id)) {
      this.stats.duplicateRequests += 1
      this.recordViolation('BRIDGE_PROTOCOL_VIOLATION', 'Duplicate request id.')
      return
    }
    this.rememberRequestId(request.id)

    const params = validateMethodParams(request.method, request.params)
    if (!params.ok) {
      this.respondError(request.id, params.code, params.reason, false)
      return
    }
    if (!this.declaredMethods.has(request.method)) {
      this.respondError(
        request.id,
        'BRIDGE_METHOD_NOT_DECLARED',
        'The view did not declare this bridge capability.',
        false,
      )
      return
    }
    if (request.method === 'ui.ready') {
      this.handleReady(request, params.value)
      return
    }
    if (request.method === 'theme.get') {
      this.respondOk(request.id, this.theme() as unknown as Record<string, unknown>)
      return
    }
    if (request.method === 'ui.resize') {
      this.respondError(
        request.id,
        'BRIDGE_INVALID_PARAMS',
        'ui.resize is a notice and takes no response.',
        false,
      )
      return
    }
    const registration = this.handlers[request.method]
    if (registration === undefined) {
      this.respondError(
        request.id,
        'CAPABILITY_UNAVAILABLE',
        'This bridge service is not available in this Host.',
        true,
      )
      return
    }
    const entry: BridgeMethodHandlerEntry =
      typeof registration === 'function' ? { handle: registration } : registration
    const run = (): Promise<void> => this.runHandler(request.id, entry, params.value)
    if (entry.serialized === true) {
      this.enqueue(request.method, run)
    } else {
      void run()
    }
  }

  /** Serialize the requests of one method: arrival order, one at a time. */
  private enqueue(method: string, run: () => Promise<void>): void {
    const previous = this.methodQueues.get(method) ?? Promise.resolve()
    const next = previous.then(run, run)
    this.methodQueues.set(
      method,
      next.then(
        () => undefined,
        () => undefined,
      ),
    )
  }

  /** Execute one service handler with its timeout and canonical error mapping. */
  private async runHandler(
    id: string,
    entry: BridgeMethodHandlerEntry,
    params: Record<string, unknown>,
  ): Promise<void> {
    let result: Record<string, unknown>
    try {
      result = await this.withTimeout(
        Promise.resolve().then(() => entry.handle(params)),
        entry.timeoutMs ?? null,
      )
    } catch (error) {
      if (this.disposed) return
      if (error instanceof BridgeError) {
        this.respondError(id, error.code, error.message, error.retryable, error.details)
      } else {
        // A handler failure never leaks its stack or message (API-ERR-002).
        this.respondError(id, 'PLUGIN_ERROR', 'The bridge service failed.', true)
      }
      return
    }
    if (this.disposed) return
    this.respondOk(id, result)
  }

  private async withTimeout<T>(work: Promise<T>, timeoutMs: number | null): Promise<T> {
    if (timeoutMs === null) return await work
    let timer: unknown = null
    try {
      return await Promise.race([
        work,
        new Promise<never>((_resolve, reject) => {
          timer = this.setTimer(() => {
            reject(new BridgeError('BRIDGE_TIMEOUT', 'The bridge service timed out.', true))
          }, timeoutMs)
        }),
      ])
    } finally {
      if (timer !== null) this.clearTimer(timer)
    }
  }

  private handleReady(request: BridgeRequestMessage, params: Record<string, unknown>): void {
    if (params['bridge_version'] !== BRIDGE_VERSION) {
      this.respondError(
        request.id,
        'BRIDGE_VERSION_UNSUPPORTED',
        'This Host does not support the requested bridge major.',
        false,
      )
      return
    }
    const result = this.readyResult ?? this.buildReadyResult()
    this.readyResult = result
    this.respondOk(request.id, result as unknown as Record<string, unknown>)
    this.onReady?.(result)
  }

  private buildReadyResult(): UiReadyResult {
    return {
      session_id: this.session.session_id,
      plugin_id: this.session.plugin_id,
      view_id: this.session.view_id,
      bridge_version: BRIDGE_VERSION,
      locale: this.session.locale,
      theme: this.theme(),
      // Declared *and active*: a capability this Host has no method for is
      // not advertised (15-01 §6.5, ARCH-004 discovery ≠ authorization).
      capabilities: [...new Set(this.capabilities)]
        .filter((capability) => CAPABILITY_METHODS[capability] !== undefined)
        .slice(0, 32),
      limits: {
        max_message_bytes: BRIDGE_LIMITS.max_message_bytes,
        max_requests_per_second: BRIDGE_LIMITS.max_requests_per_second,
        max_pending_requests: BRIDGE_LIMITS.max_pending_requests,
      },
    }
  }

  private handleNotice(notice: BridgeNoticeMessage): void {
    if (notice.method === 'protocol.violation') {
      const reported = notice.params['code']
      this.recordViolation(
        typeof reported === 'string' && BRIDGE_ERROR_CODE_PATTERN.test(reported)
          ? reported
          : 'BRIDGE_PROTOCOL_VIOLATION',
        'The child runtime reported a protocol violation.',
      )
      return
    }
    if (notice.method !== 'ui.resize') {
      this.stats.ignoredMessages += 1
      return
    }
    const params = validateMethodParams(notice.method, notice.params)
    if (!params.ok) {
      this.stats.malformedMessages += 1
      return
    }
    const rawHeight = params.value['height']
    if (typeof rawHeight !== 'number') return
    const now = this.now()
    if (now - this.lastResizeAt < UI_RESIZE_MIN_INTERVAL_MS) return
    const height = Math.max(
      UI_RESIZE_MIN_HEIGHT,
      Math.min(UI_RESIZE_MAX_HEIGHT, Math.round(rawHeight)),
    )
    if (Math.abs(height - this.lastResizeHeight) < UI_RESIZE_MIN_STEP) return
    this.lastResizeAt = now
    this.lastResizeHeight = height
    this.onResize?.(height)
  }

  private handleResponse(response: BridgeResponseMessage): void {
    const entry = this.pending.get(response.id)
    if (entry === undefined) {
      // Orphan or duplicate response: counted, never a crash.
      this.stats.orphanResponses += 1
      return
    }
    this.pending.delete(response.id)
    if (entry.timer !== null) this.clearTimer(entry.timer)
    if (response.ok) {
      entry.resolve(response.result)
    } else {
      entry.reject(
        new BridgeError(
          response.error.code,
          response.error.message,
          response.error.retryable,
          response.error.details,
        ),
      )
    }
  }

  /** Send a request to the iframe; one correlated answer, a typed timeout. */
  async request(
    method: string,
    params: Record<string, unknown> = {},
    options: { timeoutMs?: number | null } = {},
  ): Promise<Record<string, unknown>> {
    if (this.disposed || this.port === null) {
      throw new BridgeError('BRIDGE_SESSION_CLOSED', 'The bridge session is closed.')
    }
    if (!BRIDGE_METHOD_PATTERN.test(method)) {
      throw new BridgeError('BRIDGE_INVALID_PARAMS', 'The bridge method is invalid.')
    }
    if (this.pending.size >= MAX_PENDING_REQUESTS) {
      throw new BridgeError(
        'BRIDGE_RATE_LIMITED',
        'Too many pending bridge requests.',
        true,
      )
    }
    const id = this.idFactory()
    if (!BRIDGE_ID_PATTERN.test(id) || this.pending.has(id)) {
      throw new BridgeError('BRIDGE_PROTOCOL_VIOLATION', 'The generated request id is invalid.')
    }
    const message = { orbit: BRIDGE_PROTOCOL, id, method, params }
    if (serializedByteLength(message) > MAX_MESSAGE_BYTES) {
      throw new BridgeError('BRIDGE_MESSAGE_TOO_LARGE', 'The bridge request exceeds 64 KiB.')
    }
    return await new Promise<Record<string, unknown>>((resolve, reject) => {
      const timeoutMs = options.timeoutMs === undefined ? 5_000 : options.timeoutMs
      const entry: PendingRequest = { resolve, reject, timer: null }
      if (timeoutMs !== null) {
        entry.timer = this.setTimer(() => {
          this.pending.delete(id)
          reject(
            new BridgeError('BRIDGE_TIMEOUT', 'The bridge request timed out.', true, { method }),
          )
        }, timeoutMs)
      }
      this.pending.set(id, entry)
      try {
        this.port?.postMessage(message)
      } catch {
        if (entry.timer !== null) this.clearTimer(entry.timer)
        this.pending.delete(id)
        reject(new BridgeError('BRIDGE_SESSION_CLOSED', 'The bridge port is closed.'))
      }
    })
  }

  /** Send a notice to the iframe (no answer expected). */
  notify(method: string, params: Record<string, unknown> = {}): boolean {
    if (this.disposed || this.port === null) return false
    if (!BRIDGE_METHOD_PATTERN.test(method)) return false
    const message = { orbit: BRIDGE_PROTOCOL, kind: 'notice', method, params }
    if (serializedByteLength(message) > MAX_MESSAGE_BYTES) return false
    try {
      this.port.postMessage(message)
      return true
    } catch {
      return false
    }
  }

  /** Close the session (BRIDGE-007); idempotent, rejects every pending call. */
  dispose(reason = 'host-unmount'): void {
    if (this.disposed) return
    if (this.port !== null) {
      try {
        this.port.postMessage({
          orbit: BRIDGE_PROTOCOL,
          kind: 'notice',
          method: 'close',
          params: { reason },
        })
      } catch {
        // The port may already be dead.
      }
    }
    this.closePort()
    this.methodQueues.clear()
    this.window.removeEventListener('message', this.onWindowMessage)
    this.started = false
    this.disposed = true
  }

  private closePort(): void {
    if (this.port !== null) {
      this.port.removeEventListener?.('message', this.onPortMessage)
      this.port.onmessage = null
      try {
        this.port.close?.()
      } catch {
        // Already closed.
      }
      this.port = null
    }
    for (const [id, entry] of this.pending) {
      if (entry.timer !== null) this.clearTimer(entry.timer)
      entry.reject(new BridgeError('BRIDGE_SESSION_CLOSED', 'The bridge session is closed.'))
      this.pending.delete(id)
    }
  }

  private respondOk(id: string, result: Record<string, unknown>): void {
    if (this.port === null) return
    const message: BridgeResponseMessage = { orbit: BRIDGE_PROTOCOL, id, ok: true, result }
    try {
      this.port.postMessage(message)
    } catch {
      // A dead port is handled by the lifecycle owner.
    }
  }

  private respondError(
    id: string,
    code: string,
    message: string,
    retryable: boolean,
    details: Record<string, unknown> = {},
  ): void {
    if (this.port === null) return
    const response: BridgeResponseMessage = {
      orbit: BRIDGE_PROTOCOL,
      id,
      ok: false,
      error: { code, message, retryable, details },
    }
    try {
      this.port.postMessage(response)
    } catch {
      // A dead port is handled by the lifecycle owner.
    }
  }

  private rememberRequestId(id: string): void {
    this.seenRequestIds.add(id)
    this.seenRequestOrder.push(id)
    // Bounded memory: duplicate detection covers a rolling window.
    if (this.seenRequestOrder.length > 1_024) {
      const oldest = this.seenRequestOrder.shift()
      if (oldest !== undefined) this.seenRequestIds.delete(oldest)
    }
  }

  private takeToken(): boolean {
    const now = this.now()
    const elapsed = Math.max(0, now - this.lastRefillAt) / 1_000
    this.lastRefillAt = now
    this.tokens = Math.min(MAX_REQUEST_BURST, this.tokens + elapsed * MAX_REQUESTS_PER_SECOND)
    if (this.tokens < 1) return false
    this.tokens -= 1
    return true
  }

  private recordViolation(code: string, message: string): void {
    if (this.disposed) return
    const now = this.now()
    this.stats.violations += 1
    this.violationsAt = this.violationsAt.filter((at) => now - at <= VIOLATION_WINDOW_MS)
    this.violationsAt.push(now)
    this.onViolation?.({ code, message, retryable: false, details: {} })
    if (this.violationsAt.length >= MAX_VIOLATIONS) {
      this.fail(code)
    }
  }

  private fail(code: string): void {
    if (this.disposed) return
    if (this.port !== null) {
      try {
        this.port.postMessage({
          orbit: BRIDGE_PROTOCOL,
          kind: 'notice',
          method: 'close',
          params: { reason: code },
        })
      } catch {
        // Already dead.
      }
    }
    this.closePort()
    this.window.removeEventListener('message', this.onWindowMessage)
    this.started = false
    this.disposed = true
    this.onClose?.(code)
  }
}
