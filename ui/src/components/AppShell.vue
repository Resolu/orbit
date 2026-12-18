<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

import DsToastHost from '@/components/ds/feedback/DsToastHost.vue'
import CoreAuthBanner from '@/components/CoreAuthBanner.vue'
import DesktopCoreControl from '@/components/DesktopCoreControl.vue'
import EnlargePrompt from '@/components/EnlargePrompt.vue'
import FadeScrollArea from '@/components/FadeScrollArea.vue'
import GlobalHeader from '@/components/GlobalHeader.vue'
import NotificationBell from '@/components/notifications/NotificationBell.vue'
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
import { isDesktopHost } from '@/services/desktop-host'
import { HIGHLIGHT_DURATION_MS, highlightTarget } from '@/services/highlight'
import {
  createCoreNavigationSource,
  NOOP_NAVIGATION_SOURCE,
  type NavigationEventSource,
} from '@/services/navigation-events'
import {
  createCorePermissionSource,
  type PermissionEventSource,
} from '@/services/permission-events'
import {
  createCoreMonitoringEvents,
  isHealthEvent,
  parseHealthChanged,
  type MonitoringEventsConnection,
} from '@/services/monitoring-events'
import {
  applyRequestCreated,
  applyRequestDecided,
  countPendingRequests,
} from '@/services/permissions'
import { useNavigationStore } from '@/stores/navigation'
import { currentLocationPath, useRouterStore } from '@/stores/router'
import { useShellStore } from '@/stores/shell'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import type {
  AccessRequest,
  AccessRequestCreatedPayload,
  AccessRequestDecidedPayload,
  NavigationSnapshot,
  UiEventEnvelope,
} from '@/types/core-api'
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
    /** 05-04 — injectable permissions events seam (tests); production wires `/api/core/events`. */
    permissionSource?: PermissionEventSource
    /**
     * 05-04 — injectable pending-requests fetcher for the sidebar badge
     * (CUI-304, GET reconciliation); tests inject a fixture or `null` to
     * skip. Production uses the typed admin client.
     */
    pendingRequestsSnapshot?: (() => Promise<{ items: AccessRequest[] } | null>) | null
  }>(),
  { activatingPlugins: 0, path: '', navigationEvents: () => [] },
)

const store = useShellStore()
const navigation = useNavigationStore()
const router = useRouterStore()
const viewPermissions = useViewPermissionsStore()
const viewport = useViewport()
const reducedMotion = useReducedMotion()
const healthFetch = () => props.fetchImpl ?? globalThis.fetch

const paletteOpen = ref(false)
const paletteMode = ref<PaletteMode>('all')
const helpOpen = ref(false)
/** 13-02: the host bar only exists inside the Tauri desktop shell. */
const desktopHost = isDesktopHost()
const scrollArea = ref<{
  getScrollTop: () => number
  setScrollTop: (value: number) => void
} | null>(null)

let disconnect: (() => void) | null = null
let permissionDisconnect: (() => void) | null = null
let healthDisconnect: (() => void) | null = null
/** Local pending-request list backing the sidebar badge (CUI-304). */
let pendingRequests: AccessRequest[] = []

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
  // UI-EVOL-03 / CUI-317+CUI-309: hide nav/search entries whose declared
  // permission is not satisfied for the current principal. The Core
  // revalidates at every real navigation (CUI-1701) — this is display-only.
  navigation.setVisibilityFilter((item) => viewPermissions.isPermissionSatisfied(item.permission ?? null))
  for (const event of props.navigationEvents) navigation.applyEvent(event)
  // 04-08: reconcile the navigation registry by GET (DEC-T13) **before**
  // the live subscription, so a client opened after the Core registered
  // its views sees the plugin pages (CUI-308); the live `ui.navigation.`
  // `changed` events then keep the registry up to date. Best-effort: a
  // failure falls back to the previous behaviour (live events only).
  void hydrateNavigation().then(() => {
    disconnect = navigation.connect(props.navigationSource ?? createCoreNavigationSourceSafely())
    // UI-EVOL-03: the declared view permissions are evaluated Core-side
    // once the navigation registry is known (and after every grant change,
    // see the permission source below).
    void viewPermissions.evaluateViews(navigation.views)
  })
  // 05-04 — CUI-304: the pending access-requests badge follows the live
  // `core.access.request.*` events; a GET reconciliation precedes the
  // subscription (DEC-T13) and runs again on every resume.
  void reconcilePendingRequests().then(() => {
    const source = props.permissionSource ?? createCorePermissionSourceSafely()
    const unsubscribe = source.subscribe(onPermissionEvent)
    source.onResumeNeeded(() => {
      void reconcilePendingRequests()
      // A reconnect may have missed grant changes: re-evaluate everything.
      viewPermissions.invalidate()
      void viewPermissions.evaluateViews(navigation.views)
    })
    permissionDisconnect = unsubscribe
  })
  // 10-02 / CUI-207: the header indicator follows `plugin.<id>.health.changed`
  // in real time (targeted aggregate update, no global re-render).
  const healthConnection = createHealthSourceSafely()
  if (healthConnection !== null) {
    healthDisconnect = healthConnection.subscribe(onHealthEvent)
    healthConnection.onResumeNeeded?.(() => void store.refreshHealth(healthFetch()))
  }
  void nextTick(() => {
    scrollArea.value?.setScrollTop(router.readContext(router.path).scroll ?? 0)
  })
})

watch(
  () => navigation.views,
  (views) => {
    void viewPermissions.evaluateViews(views)
  },
  { deep: false },
)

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

// ------------------------------------------------- 05-04 (CUI-304) ---
function createCorePermissionSourceSafely(): PermissionEventSource {
  try {
    return createCorePermissionSource()
  } catch {
    // No WebSocket in this environment (tests, embedded host): the badge
    // keeps the GET-reconciled count.
    return {
      subscribe: () => () => {},
      onResumeNeeded: () => {},
    }
  }
}

function createHealthSourceSafely(): MonitoringEventsConnection | null {
  try {
    const connection = createCoreMonitoringEvents()
    connection.client.connect()
    return connection
  } catch {
    // No WebSocket in this environment (tests, embedded host): the header
    // keeps the GET-measured aggregate.
    return null
  }
}

function onHealthEvent(event: UiEventEnvelope): void {
  if (!isHealthEvent(event.type)) return
  const payload = parseHealthChanged(event.payload)
  if (payload === null) return
  store.applyHealthEvent(payload)
}

function createPendingRequestsFetcher(): () => Promise<{ items: AccessRequest[] } | null> {
  // Same construction rule as createCoreSnapshotFetcher (fetch binding).
  const client = new CoreAdminApiClient(
    props.fetchImpl === undefined
      ? { tokenProvider: () => null }
      : { tokenProvider: () => null, fetchImpl: props.fetchImpl },
  )
  return () => client.listAccessRequests({ state: 'pending' })
}

/** GET reconciliation of the badge count (initial + after every resume). */
async function reconcilePendingRequests(): Promise<void> {
  if (props.pendingRequestsSnapshot === null) return
  try {
    const requests = await (props.pendingRequestsSnapshot ?? createPendingRequestsFetcher())()
    if (requests && Array.isArray(requests.items)) {
      pendingRequests = requests.items
      navigation.setPendingPermissionRequests(countPendingRequests(pendingRequests))
    }
  } catch {
    // Best-effort: the badge keeps its previous value (CUI-304 keeps the
    // count derived from the last known state).
  }
}

function onPermissionEvent(event: unknown): void {
  const parsed = event as { type?: string; payload?: Record<string, unknown> }
  if (parsed.type === 'request.created') {
    pendingRequests = applyRequestCreated(
      pendingRequests,
      parsed.payload as unknown as AccessRequestCreatedPayload,
    )
    navigation.setPendingPermissionRequests(countPendingRequests(pendingRequests))
  } else if (parsed.type === 'request.decided') {
    pendingRequests = applyRequestDecided(
      pendingRequests,
      parsed.payload as unknown as AccessRequestDecidedPayload,
    )
    navigation.setPendingPermissionRequests(countPendingRequests(pendingRequests))
  } else if (parsed.type === 'grant.changed') {
    // UI-EVOL-03: a grant change can flip a view permission; the cached
    // answers are dropped and re-evaluated against the registry.
    viewPermissions.invalidate()
    void viewPermissions.evaluateViews(navigation.views)
  }
}

onUnmounted(() => {
  disconnect?.()
  disconnect = null
  permissionDisconnect?.()
  permissionDisconnect = null
  healthDisconnect?.()
  healthDisconnect = null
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
      <template #notifications><slot name="notifications"><NotificationBell /></slot></template>
    </GlobalHeader>

    <TransverseBanner :kind="store.banner" :count="store.activatingPlugins" />

    <!-- No token (or a rejected one): explain the 401 instead of an empty UI. -->
    <CoreAuthBanner />

    <!-- 13-02: desktop-only host capabilities (start/stop the Core, diagnostics). -->
    <DesktopCoreControl
      v-if="desktopHost"
      @core-started="store.refreshHealth(healthFetch())"
      @core-stopped="store.refreshHealth(healthFetch())"
    />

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
