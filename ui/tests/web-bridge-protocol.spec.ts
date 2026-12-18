/**
 * Prompt 15-04 — closed-schema validation of the `orbit.ui.bridge/1` envelope.
 *
 * Every message crossing the iframe boundary is untrusted: these tests pin the
 * accepted shape and the rejected one (unknown fields, wrong types, unbounded
 * strings, wrong message class) before any bridge logic reads a field.
 */
import { describe, expect, it } from 'vitest'

import {
  BRIDGE_LIMITS,
  BRIDGE_PROTOCOL,
  MAX_MESSAGE_BYTES,
  generateBridgeNonce,
  isJsonValue,
  parseBridgeMessage,
  serializedByteLength,
  validateAccept,
  validateBridgeNotice,
  validateBridgeRequest,
  validateBridgeResponse,
  validateHello,
  validateMethodParams,
} from '@/services/web-bridge-protocol'

const ID = 'request_01'

describe('bridge envelope validation (15-01 §6.3)', () => {
  it('accepts a well-formed request', () => {
    const result = validateBridgeRequest({
      orbit: BRIDGE_PROTOCOL,
      id: ID,
      method: 'theme.get',
      params: {},
    })
    expect(result.ok).toBe(true)
  })

  it('rejects a request with an unknown field', () => {
    const result = validateBridgeRequest({
      orbit: BRIDGE_PROTOCOL,
      id: ID,
      method: 'theme.get',
      params: {},
      extra: true,
    })
    expect(result.ok).toBe(false)
  })

  it('rejects a malformed id and a malformed method', () => {
    expect(
      validateBridgeRequest({ orbit: BRIDGE_PROTOCOL, id: 'short', method: 'theme.get', params: {} })
        .ok,
    ).toBe(false)
    expect(
      validateBridgeRequest({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        method: 'Theme Get',
        params: {},
      }).ok,
    ).toBe(false)
  })

  it('rejects a non-object params payload', () => {
    expect(
      validateBridgeRequest({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        method: 'theme.get',
        params: [],
      }).ok,
    ).toBe(false)
  })

  it('accepts a correlated success and failure response, rejects mixed ones', () => {
    expect(
      validateBridgeResponse({ orbit: BRIDGE_PROTOCOL, id: ID, ok: true, result: { a: 1 } }).ok,
    ).toBe(true)
    expect(
      validateBridgeResponse({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        ok: false,
        error: { code: 'NOT_FOUND', message: 'Missing.', retryable: false },
      }).ok,
    ).toBe(true)
    expect(
      validateBridgeResponse({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        ok: true,
        result: {},
        error: { code: 'NOT_FOUND', message: 'Missing.', retryable: false },
      }).ok,
    ).toBe(false)
  })

  it('rejects an error payload with an invalid code or an unbounded message', () => {
    expect(
      validateBridgeResponse({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        ok: false,
        error: { code: 'not a code', message: 'Missing.', retryable: false },
      }).ok,
    ).toBe(false)
    expect(
      validateBridgeResponse({
        orbit: BRIDGE_PROTOCOL,
        id: ID,
        ok: false,
        error: { code: 'NOT_FOUND', message: 'x'.repeat(301), retryable: false },
      }).ok,
    ).toBe(false)
  })

  it('accepts a notice without an id', () => {
    expect(
      validateBridgeNotice({
        orbit: BRIDGE_PROTOCOL,
        kind: 'notice',
        method: 'theme.changed',
        params: { theme: {} },
      }).ok,
    ).toBe(true)
    expect(
      validateBridgeNotice({
        orbit: BRIDGE_PROTOCOL,
        kind: 'notice',
        method: 'theme.changed',
        params: {},
        id: ID,
      }).ok,
    ).toBe(false)
  })

  it('classifies each message class and marks the rest invalid', () => {
    expect(
      parseBridgeMessage({ orbit: BRIDGE_PROTOCOL, id: ID, method: 'theme.get', params: {} }).kind,
    ).toBe('request')
    expect(
      parseBridgeMessage({ orbit: BRIDGE_PROTOCOL, id: ID, ok: true, result: {} }).kind,
    ).toBe('response')
    expect(
      parseBridgeMessage({
        orbit: BRIDGE_PROTOCOL,
        kind: 'notice',
        method: 'ui.resize',
        params: { height: 200 },
      }).kind,
    ).toBe('notice')
    expect(parseBridgeMessage({ orbit: 'other' }).kind).toBe('invalid')
    expect(parseBridgeMessage(null).kind).toBe('invalid')
  })

  it('accepts only the closed hello/accept handshake shapes', () => {
    expect(validateHello({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: 'abcdefgh' }).ok).toBe(true)
    expect(
      validateHello({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: 'abcdefgh', extra: 1 }).ok,
    ).toBe(false)
    expect(validateHello({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: '' }).ok).toBe(false)
    expect(validateAccept({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: 'abcdefgh' }).ok).toBe(
      true,
    )
    expect(validateAccept({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: 'abcdefgh' }).ok).toBe(
      false,
    )
  })
})

describe('per-method params (15-01 §6.4)', () => {
  it('accepts the base methods with their exact schema', () => {
    expect(validateMethodParams('ui.ready', { bridge_version: '1' }).ok).toBe(true)
    expect(validateMethodParams('theme.get', {}).ok).toBe(true)
    expect(validateMethodParams('ui.resize', { height: 640 }).ok).toBe(true)
  })

  it('rejects an unknown field, a wrong type and an unknown method', () => {
    expect(validateMethodParams('ui.ready', { bridge_version: '1', x: 1 }).ok).toBe(false)
    expect(validateMethodParams('ui.ready', { bridge_version: 1 }).ok).toBe(false)
    expect(validateMethodParams('theme.get', { token: 'x' }).ok).toBe(false)
    expect(validateMethodParams('ui.resize', { height: 1.5 }).ok).toBe(false)
    const unknown = validateMethodParams('not.a_method', {})
    expect(unknown.ok).toBe(false)
    if (!unknown.ok) expect(unknown.code).toBe('BRIDGE_METHOD_UNKNOWN')
  })
})

describe('bounded payloads and nonce', () => {
  it('measures the UTF-8 size and exposes the documented limits', () => {
    expect(serializedByteLength('é')).toBe(4)
    expect(BRIDGE_LIMITS.max_message_bytes).toBe(MAX_MESSAGE_BYTES)
    expect(MAX_MESSAGE_BYTES).toBe(65_536)
  })

  it('accepts JSON values only', () => {
    expect(isJsonValue({ a: [1, 'x', true, null] })).toBe(true)
    expect(isJsonValue({ a: undefined })).toBe(false)
    expect(isJsonValue({ a: () => 1 })).toBe(false)
    expect(isJsonValue(Number.NaN)).toBe(false)
  })

  it('generates a 22-character base64url nonce for 128 bits', () => {
    const nonce = generateBridgeNonce()
    expect(nonce).toMatch(/^[A-Za-z0-9_-]{22}$/)
  })
})
