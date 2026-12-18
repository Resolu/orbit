/**
 * Client of the single administration WebSocket `/api/core/events`
 * (prompt 04-04, DEC-T05).
 *
 * Responsibilities (client side of the contract documented in
 * core/src/orbit/core/api/events_ws.py):
 * - strict envelope validation (DEC-T15: `{seq, type, ts, payload}`);
 * - heartbeat watch: a silent link longer than ~2.5 heartbeats is treated
 *   as dead and reconnected (CONN-003);
 * - automatic reconnection with capped exponential backoff; on every
 *   re-open the client announces its last seen `seq` (`{"type": "resume"}`,
 *   continuing the server-side numbering) and invokes
 *   {@link CoreEventsClientOptions.onResumeNeeded} — reconciliation is done
 *   by GET, never by an event replay (DEC-T13, CUI-207);
 * - malformed frames are dropped, never propagated (CUI-202).
 */

import { coreToken } from '@/services/api-base'
import { uiTokenProvider } from '@/services/auth-token'
import type { UiEventEnvelope } from '@/types/core-api'

/** Minimal surface of WebSocket used here (injection seam for tests). */
export interface WebSocketLike {
  send(data: string): void
  close(code?: number, reason?: string): void
  onopen: ((event?: unknown) => void) | null
  onmessage: ((event: { data: unknown }) => void) | null
  onclose: ((event?: unknown) => void) | null
  onerror: ((event?: unknown) => void) | null
}

export type WebSocketFactory = (url: string) => WebSocketLike

export type CoreEventsConnectionState = 'idle' | 'connecting' | 'open' | 'closed'

export interface CoreEventsClientOptions {
  /** Absolute or relative URL of `/api/core/events` (token included by the client). */
  url: string
  /** Loopback token (OQ-05) appended as `?token=` for the handshake. */
  tokenProvider: () => string | null
  /** Every validated event frame. */
  onEvent: (event: UiEventEnvelope) => void
  /**
   * Called after every re-connection: the consumer must rebuild its state
   * by GET (DEC-T13) — the server never replays history.
   */
  onResumeNeeded?: () => void
  onStateChange?: (state: CoreEventsConnectionState) => void
  webSocketFactory?: WebSocketFactory
  /** Backoff schedule between retries (ms); the last value is reused. */
  reconnectDelaysMs?: readonly number[]
  /** Silence longer than this is a dead link (default: 2.5 × 30 s). */
  heartbeatTimeoutMs?: number
}

const DEFAULT_RECONNECT_DELAYS_MS: readonly number[] = [500, 1_000, 2_000, 4_000, 8_000]
const DEFAULT_HEARTBEAT_TIMEOUT_MS = 75_000

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Validate one frame; returns `null` for anything that is not an envelope. */
export function parseEventFrame(raw: unknown): UiEventEnvelope | null {
  if (!isRecord(raw)) return null
  const { seq, type, ts, payload } = raw
  if (typeof seq !== 'number' || !Number.isInteger(seq) || seq < 0) return null
  if (typeof type !== 'string' || type.length === 0) return null
  if (typeof ts !== 'string' || ts.length === 0) return null
  if (!isRecord(payload)) return null
  return { seq, type, ts, payload }
}

export class CoreEventsClient {
  private readonly options: CoreEventsClientOptions
  private readonly delays: readonly number[]
  private readonly heartbeatTimeoutMs: number
  private socket: WebSocketLike | null = null
  private state: CoreEventsConnectionState = 'idle'
  private lastSeq: number | null = null
  private attempt = 0
  private userClosed = false
  /** Whether the next open follows a lost link (reconnection, not first connect). */
  private sawReconnection = false
  private heartbeatTimer: ReturnType<typeof setTimeout> | null = null
  private pending: { timer: ReturnType<typeof setTimeout> } | null = null

  constructor(options: CoreEventsClientOptions) {
    this.options = options
    this.delays = options.reconnectDelaysMs ?? DEFAULT_RECONNECT_DELAYS_MS
    this.heartbeatTimeoutMs = options.heartbeatTimeoutMs ?? DEFAULT_HEARTBEAT_TIMEOUT_MS
  }

  /** Current connection state (surfaced to the shell banner, UX-006). */
  getState(): CoreEventsConnectionState {
    return this.state
  }

  /** Last event sequence number seen on the wire (resume cursor). */
  getLastSeq(): number | null {
    return this.lastSeq
  }

  /** Open the connection (idempotent while already connecting or open). */
  connect(): void {
    if (this.state === 'connecting' || this.state === 'open') return
    this.userClosed = false
    this.openSocket()
  }

  /** Close the connection and stop reconnecting (user intent). */
  close(): void {
    this.userClosed = true
    this.clearHeartbeat()
    this.clearPending()
    this.state = 'closed'
    this.options.onStateChange?.(this.state)
    this.socket?.close()
    this.socket = null
  }

  private setState(state: CoreEventsConnectionState): void {
    this.state = state
    this.options.onStateChange?.(state)
  }

  private buildUrl(): string {
    // Priority: explicit provider > token pasted in the UI > desktop injection
    // (13-02). The browser cannot set a header on the handshake, so the token
    // travels as `?token=` (accepted by the Core, auth.py).
    const token = this.options.tokenProvider() || uiTokenProvider() || coreToken() || ''
    const separator = this.options.url.includes('?') ? '&' : '?'
    return `${this.options.url}${separator}token=${encodeURIComponent(token)}`
  }

  private openSocket(): void {
    this.clearPending()
    this.setState('connecting')
    const socket = (this.options.webSocketFactory ?? defaultFactory)(this.buildUrl())
    this.socket = socket
    socket.onopen = () => {
      this.attempt = 0
      this.setState('open')
      if (this.lastSeq !== null) {
        // Continue the server-side numbering after a gap (events_ws.py).
        socket.send(JSON.stringify({ type: 'resume', last_seq: this.lastSeq }))
      }
      if (this.sawReconnection) {
        // Re-open (not the first connect): reconcile by GET (DEC-T13).
        this.sawReconnection = false
        this.options.onResumeNeeded?.()
      }
      this.armHeartbeat()
    }
    socket.onmessage = (event: { data: unknown }) => {
      this.handleFrame(event.data)
    }
    socket.onclose = () => {
      this.handleClose()
    }
    socket.onerror = () => {
      // The close event always follows; nothing else to do here.
    }
  }

  private handleFrame(data: unknown): void {
    let raw: unknown
    if (typeof data === 'string') {
      try {
        raw = JSON.parse(data) as unknown
      } catch {
        return // Malformed frame dropped (CUI-202).
      }
    } else {
      raw = data
    }
    if (!isRecord(raw)) return
    if (raw['type'] === 'heartbeat') {
      this.armHeartbeat()
      return
    }
    const envelope = parseEventFrame(raw)
    if (envelope === null) return
    this.lastSeq = envelope.seq
    this.options.onEvent(envelope)
  }

  private handleClose(): void {
    this.clearHeartbeat()
    this.socket = null
    if (this.userClosed) return
    this.sawReconnection = true
    this.scheduleReconnect()
  }

  private scheduleReconnect(): void {
    this.setState('connecting')
    const delay = this.delays[Math.min(this.attempt, this.delays.length - 1)]
    this.attempt += 1
    const timer = setTimeout(() => {
      this.pending = null
      this.openSocket()
    }, delay)
    this.pending = { timer }
  }

  private armHeartbeat(): void {
    this.clearHeartbeat()
    this.heartbeatTimer = setTimeout(() => {
      // A silent link is dead: force-close; onclose schedules the retry.
      this.socket?.close()
    }, this.heartbeatTimeoutMs)
  }

  private clearHeartbeat(): void {
    if (this.heartbeatTimer !== null) {
      clearTimeout(this.heartbeatTimer)
      this.heartbeatTimer = null
    }
  }

  private clearPending(): void {
    if (this.pending !== null) {
      clearTimeout(this.pending.timer)
      this.pending = null
    }
  }
}

function defaultFactory(url: string): WebSocketLike {
  return new WebSocket(url) as unknown as WebSocketLike
}
