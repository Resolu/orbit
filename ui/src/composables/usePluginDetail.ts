/**
 * `/plugins/{id}` detail controller (prompt 04-06, CUI-507..511, CUI-207/208).
 *
 * Responsibilities:
 * - GET detail + GET health (bounded history stands in for the incident feed
 *   until the HealthMonitor of phase 10);
 * - targeted refresh on `plugin.*.state.changed` for this plugin (CUI-207);
 * - CUI-208: if the plugin is uninstalled while the page is open, the page
 *   shows a persistent banner with the way back — never a silent 404 page;
 * - a failed load keeps an error state with retry, never a blank page.
 */

import { computed, onUnmounted, ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'
import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import type {
  PluginConfigSnapshot,
  PluginConfigUpdateResult,
  PluginDetail,
  PluginHealthReport,
  PluginState,
  UiEventEnvelope,
} from '@/types/core-api'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { translate, type TranslationKey } from '@/i18n'

/** Sources consumed by the detail page — the 04-04 contract only. */
export interface PluginDetailApi {
  getPlugin(pluginId: string): Promise<PluginDetail>
  getPluginHealth(pluginId: string): Promise<PluginHealthReport>
  getPluginConfig(pluginId: string, keys?: readonly string[]): Promise<PluginConfigSnapshot>
  updatePluginConfig(
    pluginId: string,
    patch: Record<string, unknown>,
    ifRevision: string,
  ): Promise<PluginConfigUpdateResult>
  activate(pluginId: string): Promise<unknown>
  deactivate(pluginId: string): Promise<unknown>
  stop(pluginId: string): Promise<unknown>
  resume(pluginId: string): Promise<unknown>
  uninstall(pluginId: string): Promise<unknown>
  purgeData(pluginId: string): Promise<unknown>
}

/** Same seam shape as the other pages (04-06 keeps one WS per page). */
export interface PluginDetailEventsConnection {
  subscribe(handler: (event: UiEventEnvelope) => void): () => void
  onStateChange(handler: (state: 'idle' | 'connecting' | 'open' | 'closed') => void): () => void
  onResumeNeeded?(handler: () => void): void
}

export interface UsePluginDetailOptions {
  pluginId: string
  api?: PluginDetailApi
  events?: PluginDetailEventsConnection
  preferences?: PreferenceStore
}

export function usePluginDetail(options: UsePluginDetailOptions) {
  const preferences = options.preferences ?? new LocalPreferenceStore()
  void preferences
  const pluginId = options.pluginId
  const api: PluginDetailApi = options.api ?? new CoreAdminApiClient({ tokenProvider: () => null })
  const events = options.events ?? null
  const navigation = useNavigationStore()
  const toasts = useToastStore()

  const loading = ref(true)
  const loadFailed = ref(false)
  const detail = ref<PluginDetail | null>(null)
  const health = ref<PluginHealthReport | null>(null)
  /** CUI-208: the plugin was uninstalled while the page was open. */
  const uninstalled = ref(false)
  const connectionState = ref<'idle' | 'connecting' | 'open' | 'closed'>('idle')

  const state = computed<PluginState>(() => detail.value?.state ?? 'absent')

  async function load(): Promise<void> {
    loading.value = detail.value === null
    try {
      const [nextDetail, nextHealth] = await Promise.all([
        api.getPlugin(pluginId),
        api.getPluginHealth(pluginId).catch(() => null),
      ])
      detail.value = nextDetail
      health.value = nextHealth
      loadFailed.value = false
      uninstalled.value = false
      syncNavigationState(nextDetail.state)
    } catch {
      // A previously loaded detail stays visible (UX-010); a first load
      // surfaces the error state with its retry action.
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  function syncNavigationState(newState: PluginState): void {
    // CUI-504: the sidebar reflects `active`/`disabled`; other states are
    // presentation-only there (the catalogue of `types/navigation` is open
    // on exactly these two values).
    if (newState === 'active' || newState === 'disabled') {
      navigation.setPluginState(pluginId, newState)
    }
  }

  function onEvent(envelope: UiEventEnvelope): void {
    const payload = envelope.payload
    const eventPluginId = payload['plugin_id']
    if (typeof eventPluginId !== 'string' || eventPluginId !== pluginId) return
    if (envelope.type.endsWith('.uninstalled')) {
      uninstalled.value = true
      return
    }
    if (envelope.type.endsWith('.state.changed')) {
      const newState = payload['new_state']
      if (typeof newState === 'string') {
        if (newState === 'absent') {
          uninstalled.value = true
          return
        }
        syncNavigationState(newState as PluginState)
        void load()
      }
    }
    if (envelope.type.endsWith('.health.changed')) {
      void load()
    }
  }

  let unsubscribers: Array<() => void> = []

  async function runAction(
    action: keyof Pick<
      PluginDetailApi,
      'activate' | 'deactivate' | 'stop' | 'resume' | 'uninstall' | 'purgeData'
    >,
    successKey: TranslationKey,
  ): Promise<void> {
    try {
      await api[action](pluginId)
      toasts.show({ level: 'success', message: translate(successKey, { plugin: pluginId }) })
    } catch {
      toasts.show({
        level: 'error',
        critical: true,
        message: translate('plugins.detail.loadFailed'),
      })
    }
  }

  function start(): void {
    void load()
    if (events === null) return
    unsubscribers.push(events.subscribe(onEvent))
    unsubscribers.push(
      events.onStateChange((connectionNext) => {
        connectionState.value = connectionNext
      }),
    )
    if (events.onResumeNeeded !== undefined) {
      events.onResumeNeeded(() => {
        void load()
      })
    }
  }

  function stop(): void {
    for (const unsubscribe of unsubscribers) unsubscribe()
    unsubscribers = []
  }

  onUnmounted(stop)

  return {
    loading,
    loadFailed,
    detail,
    health,
    state,
    uninstalled,
    connectionState,
    start,
    stop,
    reload: load,
    runAction,
  }
}

export type PluginDetailController = ReturnType<typeof usePluginDetail>

// The single WebSocket seam is shared with the Dashboard (one connection
// factory, one connection per page instance).
export { createCoreEventsConnection } from '@/composables/useDashboard'
