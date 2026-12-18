/**
 * Reusable layout-preference service (LAYOUT-014, DEC-J03).
 *
 * 04-03 reuses the same namespaced key/value store for the active tab, filters
 * and scroll positions. The Core-backed implementation (/api/core/preferences)
 * will replace the local adapter in 04-04 without changing this interface.
 */

export interface PreferenceStore {
  read<T>(key: string, fallback: T): T
  write<T>(key: string, value: T): void
}

const NAMESPACE = 'orbit.ui'

function browserStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

/** localStorage-backed store with an in-memory fallback when storage is unavailable. */
export class LocalPreferenceStore implements PreferenceStore {
  private readonly memory = new Map<string, string>()

  constructor(
    private readonly storage: Storage | null = browserStorage(),
    private readonly namespace: string = NAMESPACE,
  ) {}

  private fullKey(key: string): string {
    return `${this.namespace}.${key}`
  }

  read<T>(key: string, fallback: T): T {
    const full = this.fullKey(key)
    let raw: string | null
    try {
      raw = this.storage?.getItem(full) ?? this.memory.get(full) ?? null
    } catch {
      raw = this.memory.get(full) ?? null
    }
    if (raw === null) return fallback
    try {
      return JSON.parse(raw) as T
    } catch {
      // Corrupted preference: fall back rather than crashing the shell.
      return fallback
    }
  }

  write<T>(key: string, value: T): void {
    const full = this.fullKey(key)
    const raw = JSON.stringify(value)
    this.memory.set(full, raw)
    try {
      this.storage?.setItem(full, raw)
    } catch {
      // Storage quota/private mode: the in-memory value still serves this session.
    }
  }
}
