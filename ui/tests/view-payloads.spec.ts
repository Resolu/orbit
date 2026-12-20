/**
 * Prompt 15-07 — bounded, volatile memory of the invocation result payloads.
 *
 * The rule retained: entries survive a descriptor revision, expire at the
 * TTL and are evicted oldest-first beyond the count and byte bounds.
 */

import { describe, expect, it } from 'vitest'

import {
  VIEW_PAYLOAD_MAX_ENTRIES,
  VIEW_PAYLOAD_TTL_MS,
  ViewPayloadStore,
} from '@/services/view-payloads'

describe('view payload store (15-07)', () => {
  it('keeps the existing entries across a revision when asked', () => {
    const store = new ViewPayloadStore()
    expect(store.merge({ a: 1 })).toEqual({ a: 1 })
    expect(store.merge({ b: 2 }, { keepExisting: true })).toEqual({ a: 1, b: 2 })
  })

  it('starts over on a fresh mount', () => {
    const store = new ViewPayloadStore()
    store.merge({ a: 1 })
    expect(store.merge({ b: 2 })).toEqual({ b: 2 })
  })

  it('expires entries after the TTL', () => {
    let now = 0
    const store = new ViewPayloadStore({ now: () => now })
    store.merge({ a: 1 })
    now = VIEW_PAYLOAD_TTL_MS + 1
    expect(store.merge({ b: 2 }, { keepExisting: true })).toEqual({ b: 2 })
  })

  it('bounds the number of entries, evicting the oldest first', () => {
    const store = new ViewPayloadStore()
    const many: Record<string, number> = {}
    for (let index = 0; index < VIEW_PAYLOAD_MAX_ENTRIES + 4; index += 1) many[`k${index}`] = index
    const kept = store.merge(many)
    expect(Object.keys(kept)).toHaveLength(VIEW_PAYLOAD_MAX_ENTRIES)
    expect(kept['k0']).toBeUndefined()
    expect(kept[`k${VIEW_PAYLOAD_MAX_ENTRIES + 3}`]).toBe(VIEW_PAYLOAD_MAX_ENTRIES + 3)
  })

  it('bounds the serialized bytes', () => {
    const store = new ViewPayloadStore()
    const big = 'x'.repeat(600 * 1024)
    const kept = store.merge({ a: big, b: big, c: big })
    expect(Object.keys(kept)).toEqual(['c'])
  })
})
