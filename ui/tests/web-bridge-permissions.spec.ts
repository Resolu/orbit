/**
 * Prompt 15-05 — authorization of every bridge method, exercised on the real
 * `orbit.ui.bridge/1` transport (15-04).
 *
 * Three conditions, one per test and per method: the manifest declared the
 * capability, the Host registered a handler, and the call is dispatched.
 * Everything else is refused by default.
 */
import { describe, expect, it } from 'vitest'

import {
  BASE_BRIDGE_METHODS,
  BRIDGE_PROTOCOL,
  CAPABILITY_METHODS,
  KNOWN_BRIDGE_METHODS,
  type BridgeChannelLike,
  type BridgePortLike,
} from '@/services/web-bridge-protocol'
import {
  BridgeError,
  WebBridge,
  type BridgeMethodRegistration,
  type BridgeTargetLike,
  type BridgeWindowLike,
} from '@/services/web-bridge'

const NONCE = 'abcdefgh12345678'
const SESSION = {
  session_id: 'ws_0123456789abcdef0123456789abcdef',
  plugin_id: 'demo',
  view_id: 'demo.main',
  locale: 'en',
}
const THEME = {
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
    const event = new MessageEvent('message', { data, source: source as MessageEvent['source'] })
    for (const listener of [...this.listeners]) listener(event)
  }
}

class FakeTarget implements BridgeTargetLike {
  postMessage(): void {}
}

class FakePort implements BridgePortLike {
  onmessage: ((event: MessageEvent) => void) | null = null
  peer: FakePort | null = null
  readonly received: unknown[] = []
  private readonly listeners = new Set<(event: MessageEvent) => void>()

  postMessage(message: unknown): void {
    this.peer?.deliver(message)
  }

  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.add(listener)
  }

  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void {
    if (type === 'message') this.listeners.delete(listener)
  }

  start(): void {}

  close(): void {}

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
  child: FakePort
  clock: Clock
}

function createHarness(options: {
  capabilities?: readonly string[]
  handlers?: Record<string, BridgeMethodRegistration>
} = {}): Harness {
  const clock = new Clock()
  const hostWindow = new FakeWindow()
  const target = new FakeTarget()
  let child: FakePort | null = null
  let sequence = 0
  const bridge = new WebBridge({
    nonce: NONCE,
    target: () => target,
    session: SESSION,
    theme: () => THEME,
    capabilities: options.capabilities ?? [],
    handlers: options.handlers ?? {},
    window: hostWindow,
    now: () => clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    idFactory: () => `host_req_${String(sequence++).padStart(2, '0')}`,
    channelFactory: (): BridgeChannelLike => {
      const port1 = new FakePort()
      const port2 = new FakePort()
      port1.peer = port2
      port2.peer = port1
      child = port2
      return { port1, port2 }
    },
  })
  bridge.start()
  hostWindow.dispatch({ orbit: BRIDGE_PROTOCOL, kind: 'hello', nonce: NONCE }, target)
  if (child === null) throw new Error('handshake failed')
  return { bridge, child, clock }
}

async function flush(): Promise<void> {
  for (let index = 0; index < 12; index += 1) await Promise.resolve()
}

let requestSequence = 0

async function request(
  child: FakePort,
  method: string,
  params: Record<string, unknown> = {},
): Promise<Record<string, unknown>> {
  requestSequence += 1
  const id = `req_${String(requestSequence).padStart(5, '0')}`
  child.postMessage({ orbit: BRIDGE_PROTOCOL, id, method, params })
  await flush()
  const answer = child.received.find((message) => (message as { id?: string }).id === id)
  if (answer === undefined) throw new Error(`no answer for ${method}`)
  return answer as Record<string, unknown>
}

function errorCode(answer: Record<string, unknown>): string | undefined {
  return (answer['error'] as { code?: string } | undefined)?.code
}

const SERVICE_METHODS = KNOWN_BRIDGE_METHODS.filter(
  (method) => !BASE_BRIDGE_METHODS.includes(method),
)

function capabilityOf(method: string): string {
  for (const [capability, methods] of Object.entries(CAPABILITY_METHODS)) {
    if (methods.includes(method)) return capability
  }
  throw new Error(`no capability for ${method}`)
}

const okHandler = async (): Promise<Record<string, unknown>> => ({ ok: true })

describe('base methods stay available without any capability', () => {
  it('answers theme.get with no declared capability and no handler', async () => {
    const harness = createHarness()
    const answer = await request(harness.child, 'theme.get')
    expect(answer['ok']).toBe(true)
    expect(answer['result']).toEqual(THEME)
  })

  it('answers an unknown method with BRIDGE_METHOD_UNKNOWN', async () => {
    const harness = createHarness()
    const answer = await request(harness.child, 'foo.bar')
    expect(errorCode(answer)).toBe('BRIDGE_METHOD_UNKNOWN')
  })
})

describe.each(SERVICE_METHODS)('%s', (method) => {
  const capability = capabilityOf(method)

  it('is refused when the manifest did not declare its capability', async () => {
    const harness = createHarness({ capabilities: [], handlers: { [method]: okHandler } })
    const answer = await request(harness.child, method)
    expect(errorCode(answer)).toBe('BRIDGE_METHOD_NOT_DECLARED')
  })

  it('is refused when this Host has no handler for it', async () => {
    const harness = createHarness({ capabilities: [capability] })
    const answer = await request(harness.child, method)
    expect(errorCode(answer)).toBe('CAPABILITY_UNAVAILABLE')
  })

  it('is dispatched when declared and registered', async () => {
    const harness = createHarness({
      capabilities: [capability],
      handlers: { [method]: okHandler },
    })
    const answer = await request(harness.child, method)
    expect(answer['ok']).toBe(true)
    expect(answer['result']).toEqual({ ok: true })
  })
})

describe('dispatch guarantees', () => {
  it('maps a handler BridgeError to its canonical code', async () => {
    const harness = createHarness({
      capabilities: ['dialogs'],
      handlers: {
        'dialog.confirm': async () => {
          throw new BridgeError('PERMISSION_DENIED', 'Not permitted.')
        },
      },
    })
    const answer = await request(harness.child, 'dialog.confirm')
    expect(errorCode(answer)).toBe('PERMISSION_DENIED')
  })

  it('never leaks a handler exception', async () => {
    const harness = createHarness({
      capabilities: ['dialogs'],
      handlers: {
        'dialog.confirm': async () => {
          throw new Error('/srv/secret path')
        },
      },
    })
    const answer = await request(harness.child, 'dialog.confirm')
    expect(errorCode(answer)).toBe('PLUGIN_ERROR')
    expect(JSON.stringify(answer)).not.toContain('/srv/secret')
  })

  it('times out a handler after its per-method timeout', async () => {
    const harness = createHarness({
      capabilities: ['dialogs'],
      handlers: {
        'dialog.confirm': { handle: () => new Promise(() => undefined), timeoutMs: 100 },
      },
    })
    const pending = request(harness.child, 'dialog.confirm')
    harness.clock.advance(100)
    const answer = await pending
    expect(errorCode(answer)).toBe('BRIDGE_TIMEOUT')
  })

  it('serializes the requests of one method: one dialog at a time', async () => {
    const resolvers: (() => void)[] = []
    let active = 0
    let maxActive = 0
    const harness = createHarness({
      capabilities: ['dialogs'],
      handlers: {
        'dialog.confirm': {
          serialized: true,
          handle: () =>
            new Promise((resolve) => {
              active += 1
              maxActive = Math.max(maxActive, active)
              resolvers.push(() => {
                active -= 1
                resolve({ confirmed: true })
              })
            }),
        },
      },
    })
    harness.child.postMessage({
      orbit: BRIDGE_PROTOCOL,
      id: 'req_serial_01',
      method: 'dialog.confirm',
      params: { title: 'one' },
    })
    harness.child.postMessage({
      orbit: BRIDGE_PROTOCOL,
      id: 'req_serial_02',
      method: 'dialog.confirm',
      params: { title: 'two' },
    })
    await flush()
    expect(resolvers).toHaveLength(1)
    resolvers[0]?.()
    await flush()
    expect(resolvers).toHaveLength(2)
    resolvers[1]?.()
    await flush()
    const answers = harness.child.received.filter((message) =>
      String((message as { id?: string }).id).startsWith('req_serial_'),
    )
    expect(answers).toHaveLength(2)
    expect(maxActive).toBe(1)
  })

  it('dispose closes the session and drops the method queues', () => {
    const harness = createHarness({
      capabilities: ['dialogs'],
      handlers: { 'dialog.confirm': okHandler },
    })
    harness.bridge.dispose('host-unmount')
    expect(harness.bridge.connected).toBe(false)
  })
})
