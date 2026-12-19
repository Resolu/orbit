/**
 * Bounded, volatile memory of the invocation result payloads of one plugin
 * view (prompt 15-07, 03-06 §4.4).
 *
 * A payload is the `payload` of a completed `invoke` answer, keyed by its
 * `invocation_id`. It is **runtime data, never durable storage**:
 *
 * - entries expire after {@link VIEW_PAYLOAD_TTL_MS};
 * - at most {@link VIEW_PAYLOAD_MAX_ENTRIES} entries and
 *   {@link VIEW_PAYLOAD_MAX_BYTES} serialized bytes are kept (oldest first
 *   eviction);
 * - a descriptor revision **keeps** the entries, so a plugin republishing its
 *   view no longer wipes the result the user just produced (the
 *   `next_step.md` §4 complaint);
 * - the store dies with the mounted view (Stop / navigation away).
 *
 * The plugin remains the owner of its `state`; the Host never writes a
 * payload into it.
 */

export const VIEW_PAYLOAD_MAX_ENTRIES = 16
export const VIEW_PAYLOAD_MAX_BYTES = 1024 * 1024
export const VIEW_PAYLOAD_TTL_MS = 5 * 60 * 1000

interface StoredPayload {
  value: unknown
  storedAt: number
}

function byteLength(value: unknown): number {
  try {
    const encoded = JSON.stringify(value)
    if (encoded === undefined) return 0
    return new TextEncoder().encode(encoded).length
  } catch {
    return Number.POSITIVE_INFINITY
  }
}

export interface MergeOptions {
  /** Keep the entries already stored (a refresh, not a fresh mount). */
  keepExisting?: boolean
}

export class ViewPayloadStore {
  private readonly entries = new Map<string, StoredPayload>()
  private readonly now: () => number

  constructor(options: { now?: () => number } = {}) {
    this.now = options.now ?? Date.now
  }

  /**
   * Merge one descriptor's payloads and return the bounded snapshot.
   *
   * Without `keepExisting` the store starts over (fresh mount or retry); with
   * it the previous entries survive a revision change, until their TTL or the
   * bounds evict them.
   */
  merge(incoming: Record<string, unknown> = {}, options: MergeOptions = {}): Record<string, unknown> {
    if (options.keepExisting !== true) this.entries.clear()
    const stamp = this.now()
    for (const [key, value] of Object.entries(incoming)) {
      // Re-insert so the map order stays "oldest first" for eviction.
      this.entries.delete(key)
      this.entries.set(key, { value, storedAt: stamp })
    }
    this.prune()
    return this.snapshot()
  }

  snapshot(): Record<string, unknown> {
    const visible: Record<string, unknown> = {}
    for (const [key, entry] of this.entries) visible[key] = entry.value
    return visible
  }

  size(): number {
    return this.entries.size
  }

  clear(): void {
    this.entries.clear()
  }

  private prune(): void {
    const now = this.now()
    for (const [key, entry] of this.entries) {
      if (now - entry.storedAt > VIEW_PAYLOAD_TTL_MS) this.entries.delete(key)
    }
    while (this.entries.size > VIEW_PAYLOAD_MAX_ENTRIES) {
      const oldest = this.entries.keys().next().value
      if (oldest === undefined) break
      this.entries.delete(oldest)
    }
    let total = 0
    for (const entry of this.entries.values()) total += byteLength(entry.value)
    while (total > VIEW_PAYLOAD_MAX_BYTES && this.entries.size > 0) {
      const oldest = this.entries.keys().next().value
      if (oldest === undefined) break
      total -= byteLength(this.entries.get(oldest)?.value)
      this.entries.delete(oldest)
    }
  }
}
