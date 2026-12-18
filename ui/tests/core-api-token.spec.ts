import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { configureCoreRuntime, resetCoreRuntime } from '@/services/api-base'
import { resetAuthToken, setAuthToken, clearAuthToken } from '@/services/auth-token'
import { CoreAdminApiClient, CoreApiError } from '@/services/core-api'
import { CoreEventsClient, type WebSocketLike } from '@/services/core-events'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function httpClient(tokenProvider: () => string | null): {
  client: CoreAdminApiClient
  headers: () => Headers | undefined
} {
  let last: Headers | undefined
  const client = new CoreAdminApiClient({
    tokenProvider,
    baseUrl: 'http://core/api/core',
    fetchImpl: async (_input, init) => {
      last = init?.headers as Headers
      return jsonResponse(200, { items: [], total: 0 })
    },
  })
  return { client, headers: () => last }
}

class FakeWebSocket implements WebSocketLike {
  onopen: ((event?: unknown) => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event?: unknown) => void) | null = null
  onerror: ((event?: unknown) => void) | null = null
  constructor(readonly url: string) {}
  send(): void {}
  close(): void {
    this.onclose?.()
  }
}

function webSocketUrl(tokenProvider: () => string | null): string {
  let url = ''
  const client = new CoreEventsClient({
    url: 'ws://core/api/core/events',
    tokenProvider,
    onEvent: () => {},
    webSocketFactory: (target) => {
      url = target
      return new FakeWebSocket(target)
    },
  })
  client.connect()
  client.close()
  return url
}

describe('UI token wiring (OQ-05 / DEC-V23)', () => {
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

  it('sends the pasted UI token as a Bearer header', async () => {
    setAuthToken('  ui-token  ')
    const { client, headers } = httpClient(() => null)
    await client.listPlugins()
    expect(headers()?.get('Authorization')).toBe('Bearer ui-token')
  })

  it('prefers the UI token over the desktop injection', async () => {
    configureCoreRuntime({ token: 'desktop-token' })
    setAuthToken('ui-token')
    const { client, headers } = httpClient(() => null)
    await client.listPlugins()
    expect(headers()?.get('Authorization')).toBe('Bearer ui-token')
  })

  it('keeps an explicit provider first (test/embedded seams)', async () => {
    setAuthToken('ui-token')
    configureCoreRuntime({ token: 'desktop-token' })
    const { client, headers } = httpClient(() => 'explicit-token')
    await client.listPlugins()
    expect(headers()?.get('Authorization')).toBe('Bearer explicit-token')
  })

  it('falls back to the desktop injection without a UI token', async () => {
    configureCoreRuntime({ token: 'desktop-token' })
    const { client, headers } = httpClient(() => null)
    await client.listPlugins()
    expect(headers()?.get('Authorization')).toBe('Bearer desktop-token')
  })

  it('omits the header when no token exists', async () => {
    const { client, headers } = httpClient(() => null)
    await client.listPlugins()
    expect(headers()?.get('Authorization')).toBeNull()
  })

  it('appends the UI token as ?token= on the events WebSocket', () => {
    setAuthToken('ui-token')
    expect(webSocketUrl(() => '')).toBe('ws://core/api/core/events?token=ui-token')
  })

  it('WebSocket priority: explicit provider > UI > desktop', () => {
    configureCoreRuntime({ token: 'desktop-token' })
    setAuthToken('ui-token')
    expect(webSocketUrl(() => '')).toBe('ws://core/api/core/events?token=ui-token')
    expect(webSocketUrl(() => 'explicit-token')).toBe(
      'ws://core/api/core/events?token=explicit-token',
    )
    clearAuthToken()
    expect(webSocketUrl(() => '')).toBe('ws://core/api/core/events?token=desktop-token')
  })
})

describe('401 handling', () => {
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

  it('marks the token as rejected on a 401 UNAUTHENTICATED', async () => {
    const client = new CoreAdminApiClient({
      tokenProvider: () => null,
      baseUrl: 'http://core/api/core',
      fetchImpl: async () =>
        jsonResponse(401, {
          error: { code: 'UNAUTHENTICATED', message: 'Missing or invalid token.' },
        }),
    })
    const { authRequired } = await import('@/services/auth-token')
    expect(authRequired.value).toBe(false)
    await expect(client.listPlugins()).rejects.toBeInstanceOf(CoreApiError)
    expect(authRequired.value).toBe(true)
  })
})
