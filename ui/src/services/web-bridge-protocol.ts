/**
 * Wire contract of the `orbit.ui.bridge/1` protocol (15-01 §6, prompt 15-04).
 *
 * This module is the single place where a message crossing the iframe boundary
 * is validated: every value received from the plugin iframe is untrusted data
 * (15-01 §4.1), so the Host never reads a field before the closed schema of its
 * message class accepted it (BRIDGE-003).
 *
 * The protocol is deliberately closed:
 * - the common envelope is `{orbit, id, method, params}` for requests,
 *   `{orbit, id, ok, result|error}` for responses and
 *   `{orbit, kind: "notice", method, params}` for notices;
 * - unknown keys are rejected, every string is bounded and every `id` matches
 *   `[A-Za-z0-9_-]{8,64}`;
 * - per-method parameter schemas live in {@link validateMethodParams}; 15-04
 *   implements the base methods (`ui.ready`, `ui.resize`, `theme.get`) and
 *   15-05 adds the service methods to the same table.
 */

/** Protocol constant carried by every message (BRIDGE-001). */
export const BRIDGE_PROTOCOL = 'orbit.ui.bridge/1'
/** Major of the protocol implemented by this Host. */
export const BRIDGE_VERSION = '1'

/** BRIDGE-004: maximum serialized message size, each direction. */
export const MAX_MESSAGE_BYTES = 65_536
/** BRIDGE-006: maximum pending requests per session. */
export const MAX_PENDING_REQUESTS = 32
/** BRIDGE-005: request rate and burst of the token bucket. */
export const MAX_REQUESTS_PER_SECOND = 50
export const MAX_REQUEST_BURST = 100
/** BRIDGE-004/005: violations (within the window) before the session closes. */
export const MAX_VIOLATIONS = 3
export const VIOLATION_WINDOW_MS = 10_000
/** Handshake deadline without `ui.ready` (15-01 §6.2). */
export const HANDSHAKE_TIMEOUT_MS = 10_000

/** `ui.resize` bounds (WEB-SEC-008): the Host owns the final height. */
export const UI_RESIZE_MIN_HEIGHT = 120
export const UI_RESIZE_MAX_HEIGHT = 4_000
export const UI_RESIZE_MIN_STEP = 4
export const UI_RESIZE_MIN_INTERVAL_MS = 100

/** Limits advertised in the `ui.ready` answer (15-01 §6.6). */
export const BRIDGE_LIMITS = Object.freeze({
  max_message_bytes: MAX_MESSAGE_BYTES,
  max_requests_per_second: MAX_REQUESTS_PER_SECOND,
  max_pending_requests: MAX_PENDING_REQUESTS,
})

export const BRIDGE_ID_PATTERN = /^[A-Za-z0-9_-]{8,64}$/
export const BRIDGE_METHOD_PATTERN = /^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9_]*)*$/
export const BRIDGE_NONCE_PATTERN = /^[A-Za-z0-9_-]{8,128}$/
export const BRIDGE_ERROR_CODE_PATTERN = /^[A-Z][A-Z0-9_]{1,63}$/

/** Methods always available, with no capability (15-01 §4.10). */
export const BASE_BRIDGE_METHODS: readonly string[] = ['ui.ready', 'ui.resize', 'theme.get']

/** Every method of the v1 contract (15-01 §6.4). */
export const KNOWN_BRIDGE_METHODS: readonly string[] = [
  ...BASE_BRIDGE_METHODS,
  'navigate',
  'notify.toast',
  'notify.push',
  'dialog.confirm',
  'events.subscribe',
  'events.unsubscribe',
  'action.invoke',
  'api.request',
  'config.get',
  'config.save',
  'clipboard.write',
]

/** Manifest capability → methods it unlocks (15-01 §6.5). */
export const CAPABILITY_METHODS: Readonly<Record<string, readonly string[]>> = Object.freeze({
  navigate: ['navigate'],
  notify: ['notify.toast', 'notify.push'],
  dialogs: ['dialog.confirm'],
  events: ['events.subscribe', 'events.unsubscribe'],
  actions: ['action.invoke'],
  api: ['api.request'],
  'config.read': ['config.get'],
  'config.write': ['config.save'],
  clipboard: ['clipboard.write'],
})

export interface BridgeErrorPayload {
  code: string
  message: string
  retryable: boolean
  details: Record<string, unknown>
}

/** Minimal MessagePort surface (the DOM port or a test double). */
export interface BridgePortLike {
  postMessage(message: unknown): void
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  removeEventListener?(type: 'message', listener: (event: MessageEvent) => void): void
  start?(): void
  close?(): void
  onmessage: ((event: MessageEvent) => void) | null
}

/** The two ends of the private channel used after the handshake. */
export interface BridgeChannelLike {
  port1: BridgePortLike
  port2: BridgePortLike
}

export interface BridgeRequestMessage {
  orbit: typeof BRIDGE_PROTOCOL
  id: string
  method: string
  params: Record<string, unknown>
}

export type BridgeResponseMessage =
  | {
      orbit: typeof BRIDGE_PROTOCOL
      id: string
      ok: true
      result: Record<string, unknown>
    }
  | {
      orbit: typeof BRIDGE_PROTOCOL
      id: string
      ok: false
      error: BridgeErrorPayload
    }

export interface BridgeNoticeMessage {
  orbit: typeof BRIDGE_PROTOCOL
  kind: 'notice'
  method: string
  params: Record<string, unknown>
}

export interface HelloMessage {
  orbit: typeof BRIDGE_PROTOCOL
  kind: 'hello'
  nonce: string
}

export interface AcceptMessage {
  orbit: typeof BRIDGE_PROTOCOL
  kind: 'accept'
  nonce: string
}

export type ParsedBridgeMessage =
  | { kind: 'request'; message: BridgeRequestMessage }
  | { kind: 'response'; message: BridgeResponseMessage }
  | { kind: 'notice'; message: BridgeNoticeMessage }
  | { kind: 'invalid'; reason: string }

export type ValidationResult<T> = { ok: true; value: T } | { ok: false; reason: string }

function accept<T>(value: T): ValidationResult<T> {
  return { ok: true, value }
}

function reject<T>(reason: string): ValidationResult<T> {
  return { ok: false, reason }
}

/** Cross-realm plain-object check (an iframe has another `Object.prototype`). */
export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Object.prototype.toString.call(value) === '[object Object]'
}

function hasOnlyKeys(record: Record<string, unknown>, allowed: readonly string[]): boolean {
  const keys = Object.keys(record)
  if (keys.length > allowed.length) return false
  return keys.every((key) => allowed.includes(key))
}

function isBoundedString(value: unknown, min: number, max: number): value is string {
  return typeof value === 'string' && value.length >= min && value.length <= max
}

function isMethod(value: unknown): value is string {
  // Shape only: an unknown but well-formed method is a protocol-level
  // `BRIDGE_METHOD_UNKNOWN` answer, not a malformed envelope.
  return typeof value === 'string' && value.length <= 64 && BRIDGE_METHOD_PATTERN.test(value)
}

/** Depth- and size-bounded JSON value (no function, no binary, no HTML). */
export function isJsonValue(value: unknown, depth = 0): boolean {
  if (depth > 32) return false
  if (value === null) return true
  switch (typeof value) {
    case 'string':
      return value.length <= 65_536
    case 'number':
      return Number.isFinite(value)
    case 'boolean':
      return true
    case 'object':
      break
    default:
      return false
  }
  if (Array.isArray(value)) {
    return value.length <= 1_024 && value.every((entry) => isJsonValue(entry, depth + 1))
  }
  if (!isPlainObject(value)) return false
  const entries = Object.entries(value)
  return (
    entries.length <= 256 &&
    entries.every(
      ([key, entry]) => key.length <= 256 && isJsonValue(entry, depth + 1),
    )
  )
}

const BASE64URL_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

/**
 * 128-bit handshake nonce (16 random bytes, base64url without padding).
 * It travels only in the iframe fragment: never to the Core, never logged.
 */
export function generateBridgeNonce(byteLength = 16): string {
  const bytes = new Uint8Array(byteLength)
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes)
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256)
    }
  }
  let encoded = ''
  for (let index = 0; index < bytes.length; index += 3) {
    const first = bytes[index] ?? 0
    const second = bytes[index + 1]
    const third = bytes[index + 2]
    encoded += BASE64URL_ALPHABET[first >> 2]
    encoded += BASE64URL_ALPHABET[((first & 0x03) << 4) | ((second ?? 0) >> 4)]
    if (second === undefined) break
    encoded += BASE64URL_ALPHABET[((second & 0x0f) << 2) | ((third ?? 0) >> 6)]
    if (third === undefined) break
    encoded += BASE64URL_ALPHABET[third & 0x3f]
  }
  return encoded
}

/** UTF-8 size of a value once serialized (BRIDGE-004). */export function serializedByteLength(value: unknown): number {
  let text: string
  try {
    text = JSON.stringify(value) ?? ''
  } catch {
    return Number.POSITIVE_INFINITY
  }
  if (typeof TextEncoder !== 'undefined') {
    return new TextEncoder().encode(text).length
  }
  return text.length
}

function validateParamsObject(value: unknown): ValidationResult<Record<string, unknown>> {
  if (!isPlainObject(value)) return reject('params is not an object')
  if (!isJsonValue(value)) return reject('params is not bounded JSON')
  return accept(value)
}

function validateErrorPayload(value: unknown): ValidationResult<BridgeErrorPayload> {
  if (!isPlainObject(value)) return reject('error is not an object')
  if (!hasOnlyKeys(value, ['code', 'message', 'retryable', 'details'])) {
    return reject('error has unknown fields')
  }
  if (typeof value['code'] !== 'string' || !BRIDGE_ERROR_CODE_PATTERN.test(value['code'])) {
    return reject('error.code is invalid')
  }
  if (!isBoundedString(value['message'], 1, 300)) return reject('error.message is invalid')
  if (typeof value['retryable'] !== 'boolean') return reject('error.retryable is invalid')
  const details = value['details'] ?? {}
  if (!isPlainObject(details) || !isJsonValue(details)) return reject('error.details is invalid')
  return accept({
    code: value['code'],
    message: value['message'],
    retryable: value['retryable'],
    details,
  })
}

/** Closed-schema validation of a request envelope. */
export function validateBridgeRequest(value: unknown): ValidationResult<BridgeRequestMessage> {
  if (!isPlainObject(value)) return reject('request is not an object')
  if (value['orbit'] !== BRIDGE_PROTOCOL) return reject('wrong protocol')
  if (!hasOnlyKeys(value, ['orbit', 'id', 'method', 'params'])) {
    return reject('request has unknown fields')
  }
  if (typeof value['id'] !== 'string' || !BRIDGE_ID_PATTERN.test(value['id'])) {
    return reject('request.id is invalid')
  }
  if (!isMethod(value['method'])) return reject('request.method is invalid')
  const params = validateParamsObject(value['params'])
  if (!params.ok) return params
  return accept({
    orbit: BRIDGE_PROTOCOL,
    id: value['id'],
    method: value['method'],
    params: params.value,
  })
}

/** Closed-schema validation of a response envelope. */
export function validateBridgeResponse(value: unknown): ValidationResult<BridgeResponseMessage> {
  if (!isPlainObject(value)) return reject('response is not an object')
  if (value['orbit'] !== BRIDGE_PROTOCOL) return reject('wrong protocol')
  if (typeof value['id'] !== 'string' || !BRIDGE_ID_PATTERN.test(value['id'])) {
    return reject('response.id is invalid')
  }
  if (typeof value['ok'] !== 'boolean') return reject('response.ok is invalid')
  if (value['ok']) {
    if (!hasOnlyKeys(value, ['orbit', 'id', 'ok', 'result'])) {
      return reject('success response has unknown fields')
    }
    if (!isPlainObject(value['result']) || !isJsonValue(value['result'])) {
      return reject('response.result is invalid')
    }
    return accept({ orbit: BRIDGE_PROTOCOL, id: value['id'], ok: true, result: value['result'] })
  }
  if (!hasOnlyKeys(value, ['orbit', 'id', 'ok', 'error'])) {
    return reject('failure response has unknown fields')
  }
  const error = validateErrorPayload(value['error'])
  if (!error.ok) return error
  return accept({ orbit: BRIDGE_PROTOCOL, id: value['id'], ok: false, error: error.value })
}

/** Closed-schema validation of a notice envelope. */
export function validateBridgeNotice(value: unknown): ValidationResult<BridgeNoticeMessage> {
  if (!isPlainObject(value)) return reject('notice is not an object')
  if (value['orbit'] !== BRIDGE_PROTOCOL) return reject('wrong protocol')
  if (value['kind'] !== 'notice') return reject('notice.kind is invalid')
  if (!hasOnlyKeys(value, ['orbit', 'kind', 'method', 'params'])) {
    return reject('notice has unknown fields')
  }
  if (typeof value['method'] !== 'string' || !BRIDGE_METHOD_PATTERN.test(value['method'])) {
    return reject('notice.method is invalid')
  }
  const params = validateParamsObject(value['params'])
  if (!params.ok) return params
  return accept({
    orbit: BRIDGE_PROTOCOL,
    kind: 'notice',
    method: value['method'],
    params: params.value,
  })
}

/** Dispatch a raw value to its message class, or an explicit invalid reason. */
export function parseBridgeMessage(value: unknown): ParsedBridgeMessage {
  if (!isPlainObject(value)) return { kind: 'invalid', reason: 'message is not an object' }
  if (value['orbit'] !== BRIDGE_PROTOCOL) {
    return { kind: 'invalid', reason: 'wrong protocol' }
  }
  if (value['kind'] === 'notice') {
    const notice = validateBridgeNotice(value)
    return notice.ok
      ? { kind: 'notice', message: notice.value }
      : { kind: 'invalid', reason: notice.reason }
  }
  if ('ok' in value) {
    const response = validateBridgeResponse(value)
    return response.ok
      ? { kind: 'response', message: response.value }
      : { kind: 'invalid', reason: response.reason }
  }
  if ('method' in value && 'id' in value) {
    const request = validateBridgeRequest(value)
    return request.ok
      ? { kind: 'request', message: request.value }
      : { kind: 'invalid', reason: request.reason }
  }
  return { kind: 'invalid', reason: 'unclassified message' }
}

/** Closed-schema validation of the handshake `hello` (15-01 §6.2). */
export function validateHello(value: unknown): ValidationResult<HelloMessage> {
  if (!isPlainObject(value)) return reject('hello is not an object')
  if (value['orbit'] !== BRIDGE_PROTOCOL) return reject('wrong protocol')
  if (!hasOnlyKeys(value, ['orbit', 'kind', 'nonce'])) return reject('hello has unknown fields')
  if (value['kind'] !== 'hello') return reject('hello.kind is invalid')
  if (typeof value['nonce'] !== 'string' || !BRIDGE_NONCE_PATTERN.test(value['nonce'])) {
    return reject('hello.nonce is invalid')
  }
  return accept({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: value['nonce'] })
}

/** Closed-schema validation of the handshake `accept`. */
export function validateAccept(value: unknown): ValidationResult<AcceptMessage> {
  if (!isPlainObject(value)) return reject('accept is not an object')
  if (value['orbit'] !== BRIDGE_PROTOCOL) return reject('wrong protocol')
  if (!hasOnlyKeys(value, ['orbit', 'kind', 'nonce'])) return reject('accept has unknown fields')
  if (value['kind'] !== 'accept') return reject('accept.kind is invalid')
  if (typeof value['nonce'] !== 'string' || !BRIDGE_NONCE_PATTERN.test(value['nonce'])) {
    return reject('accept.nonce is invalid')
  }
  return accept({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: value['nonce'] })
}

export type MethodParamsResult =
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; code: 'BRIDGE_METHOD_UNKNOWN' | 'BRIDGE_INVALID_PARAMS'; reason: string }

/**
 * Per-method closed schema of `params`.
 *
 * The envelope was already validated; this table rejects a wrong field type or
 * an unknown key for the methods implemented in 15-04. Service methods are
 * added by 15-05 without changing the envelope contract.
 */
export function validateMethodParams(
  method: string,
  params: Record<string, unknown>,
): MethodParamsResult {
  if (!KNOWN_BRIDGE_METHODS.includes(method)) {
    return { ok: false, code: 'BRIDGE_METHOD_UNKNOWN', reason: 'method is not in the v1 contract' }
  }
  if (method === 'ui.ready') {
    if (!hasOnlyKeys(params, ['bridge_version'])) {
      return { ok: false, code: 'BRIDGE_INVALID_PARAMS', reason: 'ui.ready has unknown fields' }
    }
    if (typeof params['bridge_version'] !== 'string' || params['bridge_version'].length > 8) {
      return { ok: false, code: 'BRIDGE_INVALID_PARAMS', reason: 'bridge_version is invalid' }
    }
    return { ok: true, value: { bridge_version: params['bridge_version'] } }
  }
  if (method === 'theme.get') {
    if (!hasOnlyKeys(params, [])) {
      return { ok: false, code: 'BRIDGE_INVALID_PARAMS', reason: 'theme.get takes no params' }
    }
    return { ok: true, value: {} }
  }
  if (method === 'ui.resize') {
    if (!hasOnlyKeys(params, ['height'])) {
      return { ok: false, code: 'BRIDGE_INVALID_PARAMS', reason: 'ui.resize has unknown fields' }
    }
    const height = params['height']
    if (typeof height !== 'number' || !Number.isInteger(height)) {
      return { ok: false, code: 'BRIDGE_INVALID_PARAMS', reason: 'height is not an integer' }
    }
    return { ok: true, value: { height } }
  }
  // Service methods: the envelope is checked here, their exact schemas are
  // part of 15-05.
  return { ok: true, value: params }
}
