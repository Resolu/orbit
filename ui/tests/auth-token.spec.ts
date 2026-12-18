import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { configureCoreRuntime, resetCoreRuntime } from '@/services/api-base'
import {
  AUTH_TOKEN_STORAGE_KEY,
  authRequired,
  authToken,
  clearAuthRejected,
  clearAuthToken,
  effectiveToken,
  hasAuthToken,
  hasEffectiveToken,
  markAuthRejected,
  normalizeAuthToken,
  resetAuthToken,
  setAuthToken,
  uiTokenProvider,
} from '@/services/auth-token'

describe('auth token service (OQ-05 / DEC-V23)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetCoreRuntime()
    resetAuthToken()
  })

  afterEach(() => {
    window.localStorage.clear()
    resetCoreRuntime()
    resetAuthToken()
  })

  it('normalises a pasted token: trim, empty means absent', () => {
    expect(normalizeAuthToken('  abc  ')).toBe('abc')
    expect(normalizeAuthToken('   ')).toBeNull()
    expect(normalizeAuthToken('')).toBeNull()
    expect(normalizeAuthToken(null)).toBeNull()
    expect(normalizeAuthToken(42)).toBeNull()
  })

  it('stores the trimmed token under the namespaced localStorage key', () => {
    expect(hasAuthToken.value).toBe(false)
    expect(setAuthToken('  secret-token  ')).toBe(true)
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBe('secret-token')
    expect(authToken.value).toBe('secret-token')
    expect(uiTokenProvider()).toBe('secret-token')
    expect(hasAuthToken.value).toBe(true)
  })

  it('refuses an empty token without touching the stored one', () => {
    setAuthToken('kept')
    expect(setAuthToken('   ')).toBe(false)
    expect(authToken.value).toBe('kept')
  })

  it('clears the stored token', () => {
    setAuthToken('secret')
    clearAuthToken()
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBeNull()
    expect(authToken.value).toBeNull()
    expect(hasAuthToken.value).toBe(false)
  })

  it('reloads a token written directly to storage (test seam)', () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, '  persisted  ')
    resetAuthToken()
    expect(authToken.value).toBe('persisted')
  })

  it('prefers the UI token over the desktop-injected one', () => {
    configureCoreRuntime({ token: 'desktop-token' })
    expect(effectiveToken()).toBe('desktop-token')
    expect(hasEffectiveToken()).toBe(true)

    setAuthToken('ui-token')
    expect(effectiveToken()).toBe('ui-token')
    expect(uiTokenProvider()).toBe('ui-token')

    clearAuthToken()
    expect(effectiveToken()).toBe('desktop-token')
  })

  it('exposes no effective token when neither source provides one', () => {
    expect(effectiveToken()).toBeNull()
    expect(hasEffectiveToken()).toBe(false)
  })

  it('flags a rejected token until it is replaced or cleared', () => {
    expect(authRequired.value).toBe(false)
    markAuthRejected()
    expect(authRequired.value).toBe(true)

    setAuthToken('new-token')
    expect(authRequired.value).toBe(false)

    markAuthRejected()
    clearAuthRejected()
    expect(authRequired.value).toBe(false)
  })
})
