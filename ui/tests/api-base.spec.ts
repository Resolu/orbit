import { afterEach, describe, expect, it } from 'vitest'

import {
  configureCoreRuntime,
  coreApiBase,
  coreEventsUrl,
  coreToken,
  resetCoreRuntime,
  toWebSocketUrl,
} from '@/services/api-base'
import { healthEndpoint } from '@/services/health'

afterEach(() => {
  resetCoreRuntime()
})

describe('Core runtime endpoint (13-02)', () => {
  it('defaults to the same-origin web namespace', () => {
    expect(coreApiBase()).toBe('/api/core')
    expect(coreEventsUrl()).toBe('/api/core/events')
    expect(coreToken()).toBeNull()
  })

  it('applies the desktop runtime override to every derived URL', () => {
    configureCoreRuntime({ apiBase: 'http://127.0.0.1:8421/api/core/', token: 'secret' })
    expect(coreApiBase()).toBe('http://127.0.0.1:8421/api/core')
    expect(coreEventsUrl()).toBe('http://127.0.0.1:8421/api/core/events')
    expect(healthEndpoint()).toBe('http://127.0.0.1:8421/api/core/health')
    expect(coreToken()).toBe('secret')
  })

  it('converts absolute Core URLs to WebSocket schemes', () => {
    expect(toWebSocketUrl('http://127.0.0.1:8420/api/core/events')).toBe(
      'ws://127.0.0.1:8420/api/core/events',
    )
    expect(toWebSocketUrl('https://core.example/api/core/events')).toBe(
      'wss://core.example/api/core/events',
    )
    expect(toWebSocketUrl('ws://127.0.0.1:8420/api/core/events')).toBe(
      'ws://127.0.0.1:8420/api/core/events',
    )
  })

  it('resolves a relative URL against the page origin in the browser', () => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    expect(toWebSocketUrl('/api/core/events')).toBe(
      `${protocol}//${window.location.host}/api/core/events`,
    )
  })
})
