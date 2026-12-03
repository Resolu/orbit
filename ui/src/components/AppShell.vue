<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

import DsToastHost from '@/components/ds/feedback/DsToastHost.vue'
import EnlargePrompt from '@/components/EnlargePrompt.vue'
import FadeScrollArea from '@/components/FadeScrollArea.vue'
import GlobalHeader from '@/components/GlobalHeader.vue'
import AppSidebar from '@/components/navigation/AppSidebar.vue'
import CommandPalette from '@/components/navigation/CommandPalette.vue'
import KeyboardHelp from '@/components/navigation/KeyboardHelp.vue'
import RouteView from '@/components/pages/RouteView.vue'
import ShellStateNotice from '@/components/ShellStateNotice.vue'
import SidebarFrame from '@/components/SidebarFrame.vue'
import TransverseBanner from '@/components/TransverseBanner.vue'
import { useReducedMotion } from '@/composables/useReducedMotion'
import { useShellShortcuts } from '@/composables/useShellShortcuts'
import { useViewport } from '@/composables/useViewport'
import { translate } from '@/i18n'
import { CoreAdminApiClient } from '@/services/core-api'
import { HIGHLIGHT_DURATION_MS, highlightTarget } from '@/services/highlight'
import {
  createCoreNavigationSource,
  NOOP_NAVIGATION_SOURCE,
  type NavigationEventSource,
} from '@/services/navigation-events'
import { useNavigationStore } from '@/stores/navigation'
import { currentLocationPath, useRouterStore } from '@/stores/router'
import { useShellStore } from '@/stores/shell'
import type { NavigationSnapshot } from '@/types/core-api'
import type { NavigationEventPayload, PaletteMode } from '@/types/navigation'

const props = withDefaults(
  defineProps<{
    /** Injectable for tests; production uses the browser fetch against the dev proxy. */
    fetchImpl?: typeof fetch
    activatingPlugins?: number
    /** Deep link used at mount (tests and embedded hosts); defaults to the location. */
    path?: string
    /** Future Core event transport (04-04); no polling fallback exists. */
    navigationSource?: NavigationEventSource
    /** Fixture/initial events applied before the source subscription. */
    navigationEvents?: readonly NavigationEventPayload[]
    /**
     * 04-08 — injectable navigation snapshot fetcher (DEC-T13
     * reconciliation by GET before the live events). Production uses the
     * typed admin client; tests inject a fixture or `null` to skip.
     */
    navigationSnapshot?: (() => Promise<NavigationSnapshot | null>) | null
  }>(),
  { activatingPlugins: 0, path: '', navigationEvents: () => [] },
)

const store = useShellStore()
const navigation = useNavigationStore()
const router = useRouterStore()
const viewport = useViewport()
const reducedMotion = useReducedMotion()
const healthFetch = () => props.fetchImpl ?? globalThis.fetch

const paletteOpen = ref(false)
const paletteMode = ref<PaletteMode>('all')
const helpOpen = ref(false)
const scrollArea = ref<{
  getScrollTop: () => number
  setScrollTop: (value: number) => void
} | null>(null)

let disconnect: (() => void) | null = null

function openPalette(mode: PaletteMode): void {
  helpOpen.value = false
  paletteMode.value = mode
  paletteOpen.value = true
}

function openHelp(): void {
  paletteOpen.value = false
  helpOpen.value = true
}

watch(
  () => viewport.regime.value,
  (regime) => store.applyRegime(regime),
  { immediate: true },
)
watch(
  () => props.activatingPlugins,
  (count) => {
    store.activatingPlugins = count
  },
  { immediate: true },
)

useShellShortcuts({
  openPalette,
  openHelp,
  toggleSidebar: () => store.setSidebarCollapsed(!store.sidebarCollapsed),
  goTo: (path) => router.navigate(path),
})

/** SEARCH-004: run after the routed view is mounted so the target exists. */
let highlightTimer: ReturnType<typeof setTimeout> | null = null
watch(
  () => navigation.lastHighlight,
  (target) => {
    if (highlightTimer !== null) {
      clearTimeout(highlightTimer)
      highlightTimer = null
    }
    if (!target) return
    highlightTarget(target)
    highlightTimer = setTimeout(() => {
      if (navigation.lastHighlight === target) navigation.setLastHighlight(null)
      highlightTimer = null
    }, HIGHLIGHT_DURATION_MS)
  },
  { flush: 'post' },
)

/** LAYOUT-014 / CUI-314: scroll context follows the user across deep links. */
watch(
  () => router.path,
  (next, previous) => {
    if (previous !== undefined) {
      router.saveScroll(previous, scrollArea.value?.getScrollTop() ?? 0)
    }
    void nextTick(() => {
      scrollArea.value?.setScrollTop(router.readContext(next).scroll ?? 0)
    })
  },
)

onMounted(() => {
  void store.refreshHealth(healthFetch())
  router.setPath(props.path || currentLocationPath(), { history: 'none' })
  router.listen()
  for (const event of props.navigationEvents) navigation.applyEvent(event)
  // 04-08: reconcile the navigation registry by GET (DEC-T13) **before**
  // the live subscription, so a client opened after the Core registered
  // its views sees the plugin pages (CUI-308); the live `ui.navigation.`
  // `changed` events then keep the registry up to date. Best-effort: a
  // failure falls back to the previous behaviour (live events only).
  void hydrateNavigation().then(() => {
    disconnect = navigation.connect(props.navigationSource ?? createCoreNavigationSourceSafely())
  })
  void nextTick(() => {
    scrollArea.value?.setScrollTop(router.readContext(router.path).scroll ?? 0)
  })
})

async function hydrateNavigation(): Promise<void> {
  if (props.navigationSnapshot === null) return
  try {
    const snapshot = await (props.navigationSnapshot ?? createCoreSnapshotFetcher())()
    // Runtime shape guard: a non-conforming payload is ignored (the typed
    // contract is validated by the client; this protects against a
    // misconfigured proxy answering with a different resource).
    if (snapshot !== null && Array.isArray(snapshot.views)) {
      // CUI-501 spirit: the navigation registry only distinguishes the
      // sidebar visibility (active vs not); the fine-grained canonical
      // states are rendered by the plugins pages (plugin-states.ts).
      const states = Object.fromEntries(
        Object.entries(snapshot.plugins).map(([pluginId, state]) => [
          pluginId,
          state === 'active' ? ('active' as const) : ('disabled' as const),
        ]),
      )
      navigation.hydrate(snapshot.views, states)
    }
  } catch {
    // Reconciliation is best-effort: the live events and the offline
    // banner (health polling) cover the degraded cases (DEC-T13).
  }
}

function createCoreSnapshotFetcher(): () => Promise<NavigationSnapshot | null> {
  // No explicit `fetchImpl` in production: the client constructor binds
  // `globalThis.fetch` (an unbound native fetch invoked as a method throws
  // "Illegal invocation"). Only an injected test fetch is forwarded.
  const client = new CoreAdminApiClient(
    props.fetchImpl === undefined
      ? { tokenProvider: () => null }
      : { tokenProvider: () => null, fetchImpl: props.fetchImpl },
  )
  return () => client.getNavigationSnapshot()
}

function createCoreNavigationSourceSafely(): NavigationEventSource {
  try {
    return createCoreNavigationSource()
  } catch {
    // No WebSocket in this environment (tests, embedded host): the shell
    // keeps the static navigation registry.
    return NOOP_NAVIGATION_SOURCE
  }
}

onUnmounted(() => {
  disconnect?.()
  disconnect = null
  router.stop()
  if (highlightTimer !== null) {
    clearTimeout(highlightTimer)
    highlightTimer = null
  }
})
</script>

<template>
  <EnlargePrompt v-if="viewport.isBelowMinimum.value" />

  <div
    v-else
    class="orbit-shell"
    :data-density="store.density"
    :data-regime="viewport.regime.value"
    :data-shell-state="store.shellState"
    :data-sidebar-collapsed="store.sidebarCollapsed"
    :data-banner="store.banner ?? 'none'"
    :data-reduced-motion="reducedMotion"
    :data-route="router.route.name"
  >
    <GlobalHeader
      :health="store.health"
      :breadcrumbs="router.breadcrumbs"
      @search="openPalette('all')"
      @help="openHelp"
      @navigate="router.navigate($event)"
    >
      <template #activities><slot name="activities" /></template>
      <template #notifications><slot name="notifications" /></template>
    </GlobalHeader>

    <TransverseBanner :kind="store.banner" :count="store.activatingPlugins" />

    <div class="orbit-shell__body">
      <SidebarFrame :collapsed="store.sidebarCollapsed" @toggle="store.setSidebarCollapsed($event)">
        <template #navigation>
          <slot name="navigation">
            <AppSidebar :collapsed="store.sidebarCollapsed" />
          </slot>
        </template>
      </SidebarFrame>

      <main class="orbit-shell__main" :aria-label="translate('main.label')">
        <FadeScrollArea ref="scrollArea">
          <ShellStateNotice :state="store.shellState" @retry="store.refreshHealth(healthFetch())" />
          <slot name="content">
            <RouteView :route="router.route" />
          </slot>
        </FadeScrollArea>
      </main>
    </div>

    <CommandPalette v-model:open="paletteOpen" :mode="paletteMode" />
    <KeyboardHelp v-model:open="helpOpen" />
    <DsToastHost />
  </div>
</template>

<style scoped>
.orbit-shell {
  display: grid;
  grid-template-rows: var(--orbit-layout-header-height) auto minmax(0, 1fr);
  width: 100%;
  height: 100%;
  overflow: hidden;
  background-color: var(--orbit-color-background-primary);
}

.orbit-shell__body {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
}

.orbit-shell__main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
</style>
