import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import { LocalPreferenceStore } from '@/services/preferences'
import { setPreferenceFactory, useShellStore } from '@/stores/shell'

class FakeStorage implements Storage {
  private readonly data = new Map<string, string>()

  get length(): number {
    return this.data.size
  }

  clear(): void {
    this.data.clear()
  }

  getItem(key: string): string | null {
    return this.data.get(key) ?? null
  }

  key(index: number): string | null {
    return [...this.data.keys()][index] ?? null
  }

  removeItem(key: string): void {
    this.data.delete(key)
  }

  setItem(key: string, value: string): void {
    this.data.set(key, String(value))
  }
}

describe('layout preferences (LAYOUT-014)', () => {
  it('persists and restores density and sidebar state with namespaced keys', () => {
    const storage = new FakeStorage()
    const store = new LocalPreferenceStore(storage)

    store.write('density', 'comfortable')
    store.write('sidebar.collapsed', true)

    expect(storage.getItem('orbit.ui.density')).toBe('"comfortable"')
    expect(new LocalPreferenceStore(storage).read('density', 'default')).toBe('comfortable')
    expect(new LocalPreferenceStore(storage).read('sidebar.collapsed', false)).toBe(true)
  })

  it('falls back safely on corrupted values and unavailable storage', () => {
    const storage = new FakeStorage()
    storage.setItem('orbit.ui.density', '{not json')
    expect(new LocalPreferenceStore(storage).read('density', 'default')).toBe('default')

    const broken = {
      getItem: () => {
        throw new Error('storage disabled')
      },
      setItem: () => {
        throw new Error('quota exceeded')
      },
    } as unknown as Storage
    const store = new LocalPreferenceStore(broken)
    expect(store.read('density', 'default')).toBe('default')
    expect(() => store.write('density', 'compact')).not.toThrow()
    expect(store.read('density', 'default')).toBe('compact')
  })

  it('restores shell preferences through a reusable store across sessions', () => {
    const storage = new FakeStorage()
    setPreferenceFactory(() => new LocalPreferenceStore(storage))

    const first = useShellStore()
    first.setDensity('compact')
    first.setSidebarCollapsed(true)

    setActivePinia(createPinia())
    const restored = useShellStore()
    expect(restored.density).toBe('compact')
    expect(restored.sidebarCollapsed).toBe(true)
  })

  it('collapses the sidebar by default in compact regime until the user chooses', () => {
    const storage = new FakeStorage()
    setPreferenceFactory(() => new LocalPreferenceStore(storage))
    const store = useShellStore()

    expect(store.sidebarCollapsed).toBe(false)
    store.applyRegime('compact')
    expect(store.sidebarCollapsed).toBe(true)
    expect(store.sidebarChoiceMade).toBe(false)

    store.setSidebarCollapsed(false)
    store.applyRegime('compact')
    expect(store.sidebarCollapsed).toBe(false)
    expect(store.sidebarChoiceMade).toBe(true)
  })
})
