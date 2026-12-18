/**
 * Loopback token entered in the web UI (OQ-05 / DEC-V23, API-AUTH-001).
 *
 * The Core refuses every administration request without the loopback token
 * it generated at first launch (`<orbit-home>/state/loopback-token`, file
 * mode 0600). In the browser nothing can read that file, and the desktop
 * shell injection ({@link coreToken}) does not exist, so the user pastes the
 * token once in Settings > Connection; it is kept in the browser
 * `localStorage` under a namespaced key and sent by every HTTP client
 * (`Authorization: Bearer`) and the events WebSocket (`?token=`, browsers
 * cannot set a header on the handshake).
 *
 * Priority is **UI token > desktop-injected token**: a user who pasted a
 * token explicitly overrides whatever the shell injected. The value is never
 * logged and never written anywhere else.
 *
 * Storage is per browser profile and readable by the same local user, which
 * is accepted: the token file itself is readable by that same user (0600),
 * so this adds no new exposure.
 */

import { computed, ref } from 'vue'

import { coreToken } from '@/services/api-base'

/** Namespaced localStorage key of the pasted loopback token. */
export const AUTH_TOKEN_STORAGE_KEY = 'orbit.ui.loopback-token'

/** Trim a candidate token; an empty or non-string value means "no token". */
export function normalizeAuthToken(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  return trimmed.length > 0 ? trimmed : null
}

function readStoredToken(): string | null {
  if (typeof window === 'undefined' || window.localStorage === undefined) return null
  try {
    return normalizeAuthToken(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY))
  } catch {
    // Storage can be unavailable (private mode, disabled cookies): behave
    // like "not configured" instead of breaking the whole UI.
    return null
  }
}

const storedToken = ref<string | null>(readStoredToken())
/** Set after a 401: the UI then explains the authentication problem. */
const rejected = ref(false)

/** Token pasted in this browser, or `null`. */
export const authToken = computed(() => storedToken.value)

/** Whether a token was pasted in this browser. */
export const hasAuthToken = computed(() => storedToken.value !== null)

/** A 401 was observed since the last token change. */
export const authRejected = computed(() => rejected.value)

/**
 * Token actually used by the clients: the pasted UI token wins over the
 * desktop-shell injection ({@link coreToken}).
 *
 * A plain function (not a computed) on purpose: the desktop token is injected
 * once at bootstrap and is not reactive, so caching it would freeze the first
 * value read. The stored UI token itself is reactive for the templates.
 */
export function effectiveToken(): string | null {
  return storedToken.value ?? normalizeAuthToken(coreToken())
}

/** Whether any token (UI or desktop-injected) is available right now. */
export function hasEffectiveToken(): boolean {
  return effectiveToken() !== null
}

/** Whether the authentication banner should be shown (a 401 was observed). */
export const authRequired = computed(() => rejected.value)

/**
 * `tokenProvider` of the HTTP/WebSocket clients: the pasted UI token only.
 * The desktop injection stays the last fallback inside the clients.
 */
export function uiTokenProvider(): string | null {
  return storedToken.value
}

/**
 * Persist a pasted token (trimmed). Returns `false` for an empty value: the
 * caller shows a validation message instead of silently clearing the token.
 */
export function setAuthToken(value: string): boolean {
  const normalized = normalizeAuthToken(value)
  if (normalized === null) return false
  try {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, normalized)
  } catch {
    // In-memory value still applies for this session.
  }
  storedToken.value = normalized
  rejected.value = false
  return true
}

/** Forget the pasted token (Settings > Connection "Clear", confirmed by the page). */
export function clearAuthToken(): void {
  try {
    window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
  } catch {
    // Nothing to remove if storage is unavailable.
  }
  storedToken.value = null
  rejected.value = false
}

/** Record that the Core refused a request (401 UNAUTHENTICATED). */
export function markAuthRejected(): void {
  rejected.value = true
}

/** Drop the transient rejection flag without touching the stored token. */
export function clearAuthRejected(): void {
  rejected.value = false
}

/** Test seam: reload from storage and forget the transient rejection flag. */
export function resetAuthToken(): void {
  storedToken.value = readStoredToken()
  rejected.value = false
}
