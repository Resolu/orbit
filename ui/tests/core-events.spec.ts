import { describe, expect, it, vi } from 'vitest'

import { CoreEventsClient, parseEventFrame, type WebSocketLike } from '@/services/core-events'

/** Controllable fake WebSocket: the test drives open/message/close. */
class FakeWebSocket implements WebSocketLike {
  sent: string[] = []
  closedWith: Array<number | undefined> = []
  onopen: ((event?: unknown) => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event?: unknown) => void) | null = null
  onerror: ((event?: unknown) => void) | null = null

  constructor(readonly url: string) {}

  send(data: string): void {
    this.sent.push(data)
  }

  close(code?: number): void {
    this.closedWith.push(code)
    this.onclose?.()
  }

  serverOpen(): void {
    this.onopen?.()
  }

  serverFrame(data: unknown): void {
    this.onmessage?.({ data })
  }

  serverClose(): void {
    this.onclose?.()
  }
}

function harness(
  overrides: {
    reconnectDelaysMs?: readonly number[]
    heartbeatTimeoutMs?: number
  } = {},
) {
  const sockets: FakeWebSocket[] = []
  const events: Array<{ seq: number; type: string }> = []
  const states: string[] = []
  let reconciliations = 0
  const client = new CoreEventsClient({
    url: 'ws://core/api/core/events',
    tokenProvider: () => 'loopback-token',
    onEvent: (event) => events.push({ seq: event.seq, type: event.type }),
    onStateChange: (state) => states.push(state),
    onResumeNeeded: () => {
      reconciliations += 1
    },
    webSocketFactory: (url) => {
      const socket = new FakeWebSocket(url)
      sockets.push(socket)
      return socket
    },
    reconnectDelaysMs: overrides.reconnectDelaysMs ?? [1, 1],
    ...(overrides.heartbeatTimeoutMs === undefined
      ? {}
      : { heartbeatTimeoutMs: overrides.heartbeatTimeoutMs }),
  })
  return { client, sockets, events, states, reconciliations: () => reconciliations }
}

const frame = (seq: number, type = 'plugin.hello-world.state.changed') =>
  JSON.stringify({ seq, type, ts: '2026-12-02T20:00:00+00:00', payload: {} })

describe('CoreEventsClient — envelope validation (DEC-T15, CUI-202)', () => {
  it('accepts a well-formed envelope and forwards it', () => {
    const parsed = parseEventFrame({
      seq: 7,
      type: 'plugin.hello-world.state.changed',
      ts: '2026-12-02T20:00:00+00:00',
      payload: { new_state: 'active' },
    })
    expect(parsed).toEqual({
      seq: 7,
      type: 'plugin.hello-world.state.changed',
      ts: '2026-12-02T20:00:00+00:00',
      payload: { new_state: 'active' },
    })
  })

  it('rejects frames that are not envelopes (no crash, no propagation)', () => {
    expect(parseEventFrame(null)).toBeNull()
    expect(parseEventFrame('text')).toBeNull()
    expect(parseEventFrame({ seq: 1, type: 'x', ts: 't' })).toBeNull() // no payload
    expect(parseEventFrame({ seq: -1, type: 'x', ts: 't', payload: {} })).toBeNull()
    expect(parseEventFrame({ seq: 1.5, type: 'x', ts: 't', payload: {} })).toBeNull()
  })
})

describe('CoreEventsClient — connection lifecycle (prompt 04-04 §5)', () => {
  it('connects with the loopback token in the URL (OQ-05)', () => {
    const { client, sockets } = harness()
    client.connect()
    expect(sockets).toHaveLength(1)
    expect(sockets[0]!.url).toBe('ws://core/api/core/events?token=loopback-token')
    client.close()
  })

  it('delivers valid events and tracks the resume cursor', () => {
    const { client, sockets, events } = harness()
    client.connect()
    sockets[0]!.serverOpen()
    sockets[0]!.serverFrame(frame(1))
    sockets[0]!.serverFrame('not json')
    sockets[0]!.serverFrame({ seq: 2, type: 'core.config.changed', ts: 't', payload: {} })
    expect(events.map((event) => event.seq)).toEqual([1, 2])
    expect(client.getLastSeq()).toBe(2)
    client.close()
  })

  it('reconnects after a lost link with backoff and resumes the cursor (CONN-003)', () => {
    vi.useFakeTimers()
    try {
      const { client, sockets, reconciliations } = harness()
      client.connect()
      sockets[0]!.serverOpen()
      sockets[0]!.serverFrame(frame(41))
      sockets[0]!.serverClose()

      // Backoff delay elapses → a new socket is opened with the resume cursor.
      vi.advanceTimersByTime(5)
      expect(sockets).toHaveLength(2)
      sockets[1]!.serverOpen()
      expect(sockets[1]!.sent).toEqual([JSON.stringify({ type: 'resume', last_seq: 41 })])
      // Reconnection implies a reconciliation by GET (DEC-T13) — no replay.
      expect(reconciliations()).toBe(1)
      client.close()
    } finally {
      vi.useRealTimers()
    }
  })

  it('does not reconnect after a user-initiated close', () => {
    vi.useFakeTimers()
    try {
      const { client, sockets, states } = harness()
      client.connect()
      sockets[0]!.serverOpen()
      client.close()
      expect(sockets).toHaveLength(1)
      expect(states.at(-1)).toBe('closed')
      vi.advanceTimersByTime(10_000)
      expect(sockets).toHaveLength(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('detects a silent link (no heartbeat) and reconnects', () => {
    vi.useFakeTimers()
    try {
      const { client, sockets } = harness({ heartbeatTimeoutMs: 1_000 })
      client.connect()
      sockets[0]!.serverOpen()
      vi.advanceTimersByTime(1_500)
      // The dead link was force-closed, then re-opened after backoff.
      expect(sockets.length).toBeGreaterThanOrEqual(2)
      client.close()
    } finally {
      vi.useRealTimers()
    }
  })

  it('a heartbeat frame keeps the link alive', () => {
    vi.useFakeTimers()
    try {
      const { client, sockets } = harness({ heartbeatTimeoutMs: 1_000 })
      client.connect()
      sockets[0]!.serverOpen()
      for (let second = 0; second < 5; second += 1) {
        vi.advanceTimersByTime(500)
        sockets[0]!.serverFrame(JSON.stringify({ type: 'heartbeat', seq: 0, ts: 't' }))
      }
      expect(sockets).toHaveLength(1) // never dropped
      client.close()
    } finally {
      vi.useRealTimers()
    }
  })
})
