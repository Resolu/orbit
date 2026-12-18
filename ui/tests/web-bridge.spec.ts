/**
 * Prompt 15-04 — parent-side transport of `orbit.ui.bridge/1`.
 *
 * Real protocol behaviour on in-memory ports and windows: nonce handshake with
 * source filtering, private MessageChannel, request/response correlation,
 * timeouts, duplicate/orphan/malformed messages, size/rate/pending limits,
 * resize throttling, dispose. The last block runs the actual child runtime
 * (`core/.../web_runtime/bridge.js`) in a fake window.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it, vi } from 'vitest'

import {
  BRIDGE_PROTOCOL,
  generateBridgeNonce,
  type BridgeChannelLike,
  type BridgePortLike,
} from '@/services/web-bridge-protocol'
import {
  BridgeError,
  WebBridge,
  type BridgeTargetLike,
  type BridgeWindowLike,
  type ThemeSnapshot,
  type WebBridgeOptions,
} from '@/services/web-bridge'

const NONCE = 'abcdefgh12345678'
const SESSION = {
  session_id: 'ws_0123456789abcdef0123456789abcdef',
  plugin_id: 'demo',
  view_id: 'demo.main',
  locale: 'en',
}
const THEME: ThemeSnapshot = {
  mode: 'dark',
  density: 'default',
  reduced_motion: false,
  contrast: 'normal',
  tokens: [],
}

class FakeWindow implements BridgeWindowLike {
  readonly listeners = new Set<(event: MessageEvent) => void>()

  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.add(listener)
  }

  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.delete(listener)
  }

  dispatch(data: unknown, source: unknown): void {
    const event = new MessageEvent('message', {
      data,
      source: source as MessageEvent['source'],
    })
    for (const listener of [...this.listeners]) listener(event)
  }
}

class FakeTarget implements BridgeTargetLike {
  readonly messages: { message: unknown; transfer: unknown[] }[] = []

  postMessage(message: unknown, _targetOrigin: string, transfer: unknown[] = []): void {
    this.messages.push({ message, transfer })
  }
}

class FakePort implements BridgePortLike {
  onmessage: ((event: MessageEvent) => void) | null = null
  peer: FakePort | null = null
  closed = false
  readonly sent: unknown[] = []
  readonly received: unknown[] = []
  private readonly listeners = new Set<(event: MessageEvent) => void>()

  postMessage(message: unknown): void {
    this.sent.push(message)
    this.peer?.deliver(message)
  }

  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.add(listener)
  }

  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.delete(listener)
  }

  start(): void {}

  close(): void {
    this.closed = true
  }

  deliver(message: unknown): void {
    this.received.push(message)
    const event = new MessageEvent('message', { data: message })
    this.onmessage?.(event)
    for (const listener of [...this.listeners]) listener(event)
  }
}

class Clock {
  now = 0
  private readonly timers = new Map<number, { at: number; run: () => void }>()
  private nextId = 1

  readonly setTimeout = (handler: () => void, timeout: number): unknown => {
    const id = this.nextId++
    this.timers.set(id, { at: this.now + timeout, run: handler })
    return id
  }

  readonly clearTimeout = (handle: unknown): void => {
    if (typeof handle === 'number') this.timers.delete(handle)
  }

  advance(ms: number): void {
    const target = this.now + ms
    for (;;) {
      let dueId: number | null = null
      let dueAt = Number.POSITIVE_INFINITY
      for (const [id, timer] of this.timers) {
        if (timer.at <= target && timer.at < dueAt) {
          dueAt = timer.at
          dueId = id
        }
      }
      if (dueId === null) break
      const timer = this.timers.get(dueId)
      this.timers.delete(dueId)
      this.now = dueAt
      timer?.run()
    }
    this.now = target
  }
}

interface Harness {
  bridge: WebBridge
  clock: Clock
  hostWindow: FakeWindow
  target: FakeTarget
  channels: { port1: FakePort; port2: FakePort }[]
  childPort(): FakePort
}

function createHarness(overrides: Partial<WebBridgeOptions> = {}): Harness {
  const clock = new Clock()
  const hostWindow = new FakeWindow()
  const target = new FakeTarget()
  const channels: { port1: FakePort; port2: FakePort }[] = []
  let sequence = 0
  const bridge = new WebBridge({
    nonce: NONCE,
    target: () => target,
    session: SESSION,
    theme: () => THEME,
    window: hostWindow,
    channelFactory: (): BridgeChannelLike => {
      const port1 = new FakePort()
      const port2 = new FakePort()
      port1.peer = port2
      port2.peer = port1
      channels.push({ port1, port2 })
      return { port1, port2 }
    },
    now: () => clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    idFactory: () => `request_${String(sequence++).padStart(2, '0')}`,
    ...overrides,
  })
  bridge.start()
  return {
    bridge,
    clock,
    hostWindow,
    target,
    channels,
    childPort: () => {
      const channel = channels.at(-1)
      if (channel === undefined) throw new Error('no channel yet')
      return channel.port2
    },
  }
}

function handshake(harness: Harness): FakePort {
  harness.hostWindow.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: NONCE }, harness.target)
  return harness.childPort()
}

function sendRequest(
  port: FakePort,
  id: string,
  method: string,
  params: Record<string, unknown> = {},
): Record<string, unknown> {
  port.postMessage({ orbit: BRIDGE_PROTOCOL, id, method, params })
  const answer = port.received.at(-1)
  if (typeof answer !== 'object' || answer === null) throw new Error('no answer')
  return answer as Record<string, unknown>
}

describe('handshake (15-01 §6.2, BRIDGE-002)', () => {
  it('ignores a hello from another frame', () => {
    const harness = createHarness()
    harness.hostWindow.dispatch(
      { orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: NONCE },
      new FakeTarget(),
    )
    expect(harness.target.messages).toHaveLength(0)
  })

  it('ignores a hello with a wrong nonce or an extra field', () => {
    const harness = createHarness()
    harness.hostWindow.dispatch(
      { orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: 'wrongnonce1234' },
      harness.target,
    )
    harness.hostWindow.dispatch(
      { orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: NONCE, extra: true },
      harness.target,
    )
    expect(harness.target.messages).toHaveLength(0)
  })

  it('accepts the matching hello with a transferred port, then ignores window messages', () => {
    const harness = createHarness()
    const child = handshake(harness)
    expect(harness.target.messages).toHaveLength(1)
    const accept = harness.target.messages[0]?.message as Record<string, unknown>
    expect(accept).toMatchObject({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: NONCE })
    expect(harness.target.messages[0]?.transfer).toEqual([child])

    harness.hostWindow.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: NONCE }, harness.target)
    expect(harness.target.messages).toHaveLength(1)
    expect(harness.hostWindow.listeners.size).toBe(0)
  })

  it('re-arms the handshake after a frame load (resetHandshake)', () => {
    const harness = createHarness()
    const first = handshake(harness)
    expect(first).toBeDefined()
    harness.bridge.resetHandshake(NONCE)
    expect(harness.bridge.connected).toBe(false)
    handshake(harness)
    expect(harness.target.messages).toHaveLength(2)
  })
})

describe('ui.ready and base methods', () => {
  it('answers ui.ready with the session, theme, capabilities and limits', () => {
    const harness = createHarness()
    const child = handshake(harness)
    const response = sendRequest(child, 'ready_001', 'ui.ready', { bridge_version: '1' })
    expect(response['ok']).toBe(true)
    const result = response['result'] as Record<string, unknown>
    expect(result).toMatchObject({
      session_id: SESSION.session_id,
      plugin_id: 'demo',
      view_id: 'demo.main',
      bridge_version: '1',
      locale: 'en',
      capabilities: [],
      limits: { max_message_bytes: 65_536, max_requests_per_second: 50, max_pending_requests: 32 },
    })
    expect(result['theme']).toEqual(THEME)
  })

  it('refuses an unsupported bridge major', () => {
    const harness = createHarness()
    const child = handshake(harness)
    const response = sendRequest(child, 'ready_002', 'ui.ready', { bridge_version: '2' })
    expect(response['ok']).toBe(false)
    expect((response['error'] as Record<string, unknown>)['code']).toBe('BRIDGE_VERSION_UNSUPPORTED')
  })

  it('answers theme.get and refuses extra params', () => {
    const harness = createHarness()
    const child = handshake(harness)
    expect(sendRequest(child, 'theme_001', 'theme.get')['ok']).toBe(true)
    const extra = sendRequest(child, 'theme_002', 'theme.get', { token: 'x' })
    expect((extra['error'] as Record<string, unknown>)['code']).toBe('BRIDGE_INVALID_PARAMS')
  })

  it('distinguishes unknown and not-declared methods', () => {
    const harness = createHarness()
    const child = handshake(harness)
    const unknown = sendRequest(child, 'method_01', 'foo.bar')
    expect((unknown['error'] as Record<string, unknown>)['code']).toBe('BRIDGE_METHOD_UNKNOWN')
    const notDeclared = sendRequest(child, 'method_02', 'navigate', { view_id: 'demo.other' })
    expect((notDeclared['error'] as Record<string, unknown>)['code']).toBe(
      'BRIDGE_METHOD_NOT_DECLARED',
    )
  })

  it('clamps and throttles ui.resize notices', () => {
    const onResize = vi.fn()
    const harness = createHarness({ onResize })
    const child = handshake(harness)
    child.postMessage({
      orbit: BRIDGE_PROTOCOL,
      kind: 'notice',
      method: 'ui.resize',
      params: { height: 5_000 },
    })
    expect(onResize).toHaveBeenLastCalledWith(4_000)
    // Same tick: ignored (>= 100 ms between accepted resizes).
    child.postMessage({
      orbit: BRIDGE_PROTOCOL,
      kind: 'notice',
      method: 'ui.resize',
      params: { height: 200 },
    })
    expect(onResize).toHaveBeenCalledTimes(1)
    harness.clock.advance(100)
    child.postMessage({
      orbit: BRIDGE_PROTOCOL,
      kind: 'notice',
      method: 'ui.resize',
      params: { height: 10 },
    })
    expect(onResize).toHaveBeenLastCalledWith(120)
  })
})

describe('requests from the Host', () => {
  it('correlates one response to its request', async () => {
    const harness = createHarness()
    const child = handshake(harness)
    const promise = harness.bridge.request('theme.get', {}, { timeoutMs: 1_000 })
    const sent = child.received.at(-1) as Record<string, unknown>
    expect(sent['method']).toBe('theme.get')
    child.postMessage({ orbit: BRIDGE_PROTOCOL, id: sent['id'], ok: true, result: { value: 1 } })
    await expect(promise).resolves.toEqual({ value: 1 })
  })

  it('rejects a request at timeout', async () => {
    const harness = createHarness()
    handshake(harness)
    const promise = harness.bridge.request('theme.get', {}, { timeoutMs: 100 })
    const expectation = expect(promise).rejects.toMatchObject({ code: 'BRIDGE_TIMEOUT' })
    harness.clock.advance(100)
    await expectation
  })

  it('rejects pending requests when the port closes', async () => {
    const harness = createHarness()
    handshake(harness)
    const promise = harness.bridge.request('theme.get', {}, { timeoutMs: null })
    harness.bridge.dispose()
    await expect(promise).rejects.toMatchObject({ code: 'BRIDGE_SESSION_CLOSED' })
  })

  it('refuses more than 32 pending requests', async () => {
    const harness = createHarness()
    handshake(harness)
    const pending = Array.from({ length: 32 }, () =>
      harness.bridge.request('theme.get', {}, { timeoutMs: null }).catch(() => undefined),
    )
    await expect(
      harness.bridge.request('theme.get', {}, { timeoutMs: null }),
    ).rejects.toMatchObject({ code: 'BRIDGE_RATE_LIMITED' })
    harness.bridge.dispose()
    await Promise.all(pending)
  })

  it('ignores an orphan or duplicate response and counts it', async () => {
    const harness = createHarness()
    const child = handshake(harness)
    const promise = harness.bridge.request('theme.get', {}, { timeoutMs: 1_000 })
    const sent = child.received.at(-1) as Record<string, unknown>
    const answer = { orbit: BRIDGE_PROTOCOL, id: sent['id'], ok: true, result: {} }
    child.postMessage(answer)
    child.postMessage(answer)
    await promise
    expect(harness.bridge.statistics.orphanResponses).toBe(1)
  })
})

describe('protocol violations and limits', () => {
  it('closes after three duplicate request ids', () => {
    const onClose = vi.fn()
    const harness = createHarness({ onClose })
    const child = handshake(harness)
    const request = { orbit: BRIDGE_PROTOCOL, id: 'duplicate_1', method: 'theme.get', params: {} }
    child.postMessage(request)
    child.postMessage(request)
    child.postMessage(request)
    child.postMessage(request)
    expect(harness.bridge.statistics.duplicateRequests).toBe(3)
    expect(onClose).toHaveBeenCalledWith('BRIDGE_PROTOCOL_VIOLATION')
  })

  it('closes after three malformed messages', () => {
    const onClose = vi.fn()
    const harness = createHarness({ onClose })
    const child = handshake(harness)
    for (let index = 0; index < 3; index += 1) {
      child.postMessage({ orbit: BRIDGE_PROTOCOL, id: 'short', method: 'theme.get', params: {} })
    }
    expect(harness.bridge.statistics.malformedMessages).toBe(3)
    expect(onClose).toHaveBeenCalledWith('BRIDGE_PROTOCOL_VIOLATION')
  })

  it('closes after three oversized messages', () => {
    const onClose = vi.fn()
    const harness = createHarness({ onClose })
    const child = handshake(harness)
    const huge = {
      orbit: BRIDGE_PROTOCOL,
      id: 'large_0001',
      method: 'theme.get',
      params: { blob: 'x'.repeat(70_000) },
    }
    child.postMessage(huge)
    child.postMessage(huge)
    child.postMessage(huge)
    expect(onClose).toHaveBeenCalledWith('BRIDGE_MESSAGE_TOO_LARGE')
  })

  it('rate-limits a burst then closes after three violations', () => {
    const onClose = vi.fn()
    const harness = createHarness({ onClose })
    const child = handshake(harness)
    for (let index = 0; index < 103; index += 1) {
      child.postMessage({
        orbit: BRIDGE_PROTOCOL,
        id: `burst_${String(index).padStart(3, '0')}`,
        method: 'theme.get',
        params: {},
      })
    }
    expect(harness.bridge.statistics.rateLimited).toBeGreaterThanOrEqual(3)
    const limited = child.received.filter(
      (message) =>
        (message as { error?: { code?: string } }).error?.code === 'BRIDGE_RATE_LIMITED',
    )
    expect(limited.length).toBeGreaterThanOrEqual(1)
    expect(onClose).toHaveBeenCalledWith('BRIDGE_RATE_LIMITED')
  })

  it('disposes cleanly: close notice, closed port, rejected waits, idempotent', async () => {
    const harness = createHarness()
    const child = handshake(harness)
    const promise = harness.bridge.request('theme.get', {}, { timeoutMs: null })
    harness.bridge.dispose('host-unmount')
    await expect(promise).rejects.toBeInstanceOf(BridgeError)
    expect(child.received).toContainEqual({
      orbit: BRIDGE_PROTOCOL,
      kind: 'notice',
      method: 'close',
      params: { reason: 'host-unmount' },
    })
    expect(harness.bridge.connected).toBe(false)
    const count = child.received.length
    harness.bridge.dispose('host-unmount')
    expect(child.received).toHaveLength(count)
  })
})

// ------------------------------------------------------------- child runtime ---

interface RuntimeHarness {
  orbit: {
    version: string
    ready: Promise<Record<string, unknown>>
    request(method: string, params?: Record<string, unknown>): Promise<unknown>
    theme: {
      get(): unknown
      onChange(listener: (theme: unknown) => void): () => void
    }
    resize(height: number): void
  }
  parentMessages: Record<string, unknown>[]
  port: FakePort
  documentElement: { dataset: Record<string, string> }
  themeStyle(): { textContent: string } | null
  dispatch(data: unknown, ports?: unknown[]): void
  closeNotice(): void
}

function runtimeHarness(nonce = 'abcdefgh12345678', preexistingOrbit?: unknown): RuntimeHarness {
  const source = readFileSync(
    resolve(process.cwd(), '../core/src/orbit/core/ui/web_runtime/bridge.js'),
    'utf8',
  )
  const parentMessages: Record<string, unknown>[] = []
  const parent = {
    postMessage(message: Record<string, unknown>) {
      parentMessages.push(message)
    },
  }
  const listeners = new Set<(event: Record<string, unknown>) => void>()
  const documentElement = { dataset: {} as Record<string, string> }
  let themeStyle: { id: string; textContent: string } | null = null
  const document = {
    documentElement,
    head: {
      appendChild(element: { id: string; textContent: string }) {
        if (element.id === 'orbit-theme-values') themeStyle = element
      },
    },
    getElementById(id: string) {
      return id === 'orbit-theme-values' ? themeStyle : null
    },
    createElement() {
      return { id: '', textContent: '' }
    },
  }
  const fakeWindow = {
    location: { hash: `#orbit=${nonce}` },
    parent,
    document,
    addEventListener(type: string, listener: (event: Record<string, unknown>) => void) {
      if (type === 'message') listeners.add(listener)
    },
    removeEventListener(type: string, listener: (event: Record<string, unknown>) => void) {
      if (type === 'message') listeners.delete(listener)
    },
  }
  if (preexistingOrbit !== undefined) {
    const windowRecord = fakeWindow as Record<string, unknown>
    windowRecord['orbit'] = preexistingOrbit
  }
  new Function('window', source)(fakeWindow)
  const port = new FakePort()
  const harness: RuntimeHarness = {
    orbit: (fakeWindow as unknown as { orbit: RuntimeHarness['orbit'] }).orbit,
    parentMessages,
    port,
    documentElement,
    themeStyle: () => themeStyle,
    dispatch(data: unknown, ports: unknown[] = []) {
      const event = { source: parent, data, ports }
      for (const listener of [...listeners]) listener(event)
    },
    closeNotice() {
      port.onmessage?.(
        new MessageEvent('message', {
          data: {
            orbit: BRIDGE_PROTOCOL,
            kind: 'notice',
            method: 'close',
            params: { reason: 'host-unmount' },
          },
        }),
      )
    },
  }
  return harness
}

function acceptRuntime(harness: RuntimeHarness): Record<string, unknown> {
  harness.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: 'abcdefgh12345678' }, [
    harness.port,
  ])
  const ready = harness.port.sent.find(
    (message) => (message as { method?: string }).method === 'ui.ready',
  )
  if (ready === undefined) throw new Error('ui.ready was not sent')
  return ready as Record<string, unknown>
}

function answerReady(harness: RuntimeHarness, ready: Record<string, unknown>): void {
  harness.port.onmessage?.(
    new MessageEvent('message', {
      data: {
        orbit: BRIDGE_PROTOCOL,
        id: ready['id'],
        ok: true,
        result: {
          session_id: 'ws_1',
          plugin_id: 'demo',
          view_id: 'demo.main',
          bridge_version: '1',
          locale: 'en',
          capabilities: [],
          limits: {
            max_message_bytes: 65_536,
            max_requests_per_second: 50,
            max_pending_requests: 32,
          },
          theme: {
            mode: 'light',
            density: 'compact',
            reduced_motion: true,
            contrast: 'more',
            tokens: [
              { name: 'surface.primary', css_var: '--orbit-surface-primary', value: '#fff' },
            ],
          },
        },
      },
    }),
  )
}

describe('child runtime bridge.js (15-01 §6.8)', () => {
  it('posts the hello with the fragment nonce and waits for accept', () => {
    const harness = runtimeHarness()
    expect(harness.parentMessages[0]).toMatchObject({
      orbit: BRIDGE_PROTOCOL,
      kind: 'hello',
      nonce: 'abcdefgh12345678',
    })
  })

  it('ignores an accept from a wrong nonce, accepts the right one and sends ui.ready', () => {
    const harness = runtimeHarness()
    harness.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: 'wrongnonce1234' })
    expect(harness.port.sent).toHaveLength(0)
    const ready = acceptRuntime(harness)
    expect(ready).toMatchObject({ method: 'ui.ready', params: { bridge_version: '1' } })
  })

  it('queues calls before ready, flushes them, and applies the theme', async () => {
    const harness = runtimeHarness()
    const queued = harness.orbit.request('theme.get', {})
    const ready = acceptRuntime(harness)
    expect(harness.port.sent.some((m) => (m as { method?: string }).method === 'theme.get')).toBe(
      false,
    )
    answerReady(harness, ready)
    await harness.orbit.ready
    await Promise.resolve()
    const sent = harness.port.sent.find(
      (message) => (message as { method?: string }).method === 'theme.get',
    )
    expect(sent).toBeDefined()
    harness.port.onmessage?.(
      new MessageEvent('message', {
        data: { orbit: BRIDGE_PROTOCOL, id: (sent as Record<string, unknown>)['id'], ok: true, result: {} },
      }),
    )
    await expect(queued).resolves.toEqual({})

    expect(harness.documentElement.dataset['theme']).toBe('light')
    expect(harness.documentElement.dataset['density']).toBe('compact')
    expect(harness.documentElement.dataset['reducedMotion']).toBe('true')
    expect(harness.themeStyle()?.textContent).toContain('--orbit-surface-primary:#fff;')
  })

  it('notifies theme.onChange on a theme.changed notice', async () => {
    const harness = runtimeHarness()
    const ready = acceptRuntime(harness)
    answerReady(harness, ready)
    await harness.orbit.ready
    const listener = vi.fn()
    harness.orbit.theme.onChange(listener)
    harness.port.onmessage?.(
      new MessageEvent('message', {
        data: {
          orbit: BRIDGE_PROTOCOL,
          kind: 'notice',
          method: 'theme.changed',
          params: { theme: { mode: 'dark', density: 'comfortable', tokens: [] } },
        },
      }),
    )
    expect(listener).toHaveBeenCalledTimes(1)
    expect(harness.documentElement.dataset['density']).toBe('comfortable')
  })

  it('rejects pending calls when the Host closes the session', async () => {
    const harness = runtimeHarness()
    const ready = acceptRuntime(harness)
    answerReady(harness, ready)
    await harness.orbit.ready
    const pending = harness.orbit.request('theme.get', {})
    harness.closeNotice()
    await expect(pending).rejects.toMatchObject({ code: 'BRIDGE_SESSION_CLOSED' })
  })

  it('bounds orbit.resize to the documented range', async () => {
    const harness = runtimeHarness()
    const ready = acceptRuntime(harness)
    answerReady(harness, ready)
    await harness.orbit.ready
    harness.orbit.resize(10_000)
    const notice = harness.port.sent.at(-1) as Record<string, unknown>
    expect(notice).toMatchObject({ kind: 'notice', method: 'ui.resize', params: { height: 4000 } })
  })

  it('generates protocol nonces as 128-bit base64url', () => {
    expect(generateBridgeNonce()).toMatch(/^[A-Za-z0-9_-]{22}$/)
  })

  it('never overwrites an existing window.orbit and signals the violation', () => {
    const existing = { marker: 'plugin-owned' }
    const harness = runtimeHarness('abcdefgh12345678', existing)
    harness.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'accept', nonce: 'abcdefgh12345678' }, [
      harness.port,
    ])
    expect(harness.port.sent).toContainEqual(
      expect.objectContaining({ method: 'protocol.violation' }),
    )
    expect(harness.port.sent.some((m) => (m as { method?: string }).method === 'ui.ready')).toBe(
      false,
    )
    expect((harness.orbit as unknown as { marker: string }).marker).toBe('plugin-owned')
  })
})
