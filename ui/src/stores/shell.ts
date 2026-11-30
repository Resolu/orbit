import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { fetchHealth } from '@/services/health'
import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import {
  INITIAL_HEALTH,
  type BannerKind,
  type Density,
  type HealthSnapshot,
  type ShellState,
  type WidthRegime,
} from '@/types/shell'

let preferenceFactory: () => PreferenceStore = () => new LocalPreferenceStore()

/** Test seam: inject a preference store before creating the Pinia instance. */
export function setPreferenceFactory(factory: () => PreferenceStore): void {
  preferenceFactory = factory
}

export function resetPreferenceFactory(): void {
  preferenceFactory = () => new LocalPreferenceStore()
}

/** Shell-wide state: persisted preferences, health measurement and banner priority. */
export const useShellStore = defineStore('shell', () => {
  const preferences = preferenceFactory()

  const density = ref<Density>(preferences.read<Density>('density', 'default'))
  const sidebarCollapsed = ref(preferences.read<boolean>('sidebar.collapsed', false))
  const sidebarChoiceMade = ref(preferences.read<boolean>('sidebar.choice-made', false))
  const health = ref<HealthSnapshot>({ ...INITIAL_HEALTH })
  const shellState = ref<ShellState>('loading')
  const activatingPlugins = ref(0)

  function setDensity(next: Density): void {
    density.value = next
    preferences.write('density', next)
  }

  function setSidebarCollapsed(next: boolean, fromUser = true): void {
    sidebarCollapsed.value = next
    if (fromUser) {
      sidebarChoiceMade.value = true
      preferences.write('sidebar.collapsed', next)
      preferences.write('sidebar.choice-made', true)
    }
  }

  /** Compact regime collapses the sidebar by default unless the user chose a state (LAYOUT-015). */
  function applyRegime(regime: WidthRegime): void {
    if (regime === 'compact' && !sidebarChoiceMade.value) {
      setSidebarCollapsed(true, false)
    }
  }

  async function refreshHealth(impl: typeof fetch = globalThis.fetch): Promise<void> {
    const snapshot = await fetchHealth(impl)
    health.value = snapshot
    if (snapshot.status === 'offline') {
      shellState.value = 'offline'
    } else if (snapshot.reason === 'invalid') {
      shellState.value = 'error'
    } else {
      shellState.value = 'success'
    }
  }

  /** Offline always wins over startup (UI 02 §2.1). */
  const banner = computed<BannerKind>(() => {
    if (health.value.status === 'offline') return 'offline'
    if (activatingPlugins.value > 0) return 'startup'
    return null
  })

  return {
    density,
    sidebarCollapsed,
    sidebarChoiceMade,
    health,
    shellState,
    activatingPlugins,
    banner,
    setDensity,
    setSidebarCollapsed,
    applyRegime,
    refreshHealth,
    setShellState: (next: ShellState) => {
      shellState.value = next
    },
  }
})
