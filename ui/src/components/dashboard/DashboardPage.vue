<script setup lang="ts">
/**
 * `/dashboard` page (prompt 04-05).
 *
 * Anatomy of UI 04 §2: view header (DASH-001) — metric cards (DASH-002/003)
 * — Activity Feed as the single main zone (DASH-004) — « État du système »
 * side panel of 320 px (LAYOUT-011, overlay in compact). The page answers
 * only "in what state is my ecosystem?" (VIS-ID-001) from the 04-04 admin
 * API; it stays useful with zero plugins (CUI-001) and renders « — » for
 * any missing data (METRIC-004).
 */
import { computed, onMounted, ref, watch } from 'vue'

import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import { useViewport } from '@/composables/useViewport'
import {
  createCoreEventsConnection,
  useDashboard,
  type DashboardApi,
  type DashboardEventsConnection,
  type UseDashboardOptions,
} from '@/composables/useDashboard'
import type { DashboardFeedItem } from '@/services/dashboard-data'
import type { PreferenceStore } from '@/services/preferences'
import type { CoreEventsConnectionState } from '@/services/core-events'
import { useRouterStore } from '@/stores/router'
import { translate } from '@/i18n'
import type { ConnectionState } from '@/components/ds/types'

import DashboardFeed from './DashboardFeed.vue'
import DashboardMetrics from './DashboardMetrics.vue'
import DashboardViewHeader from './DashboardViewHeader.vue'
import SystemStatusPanel from './SystemStatusPanel.vue'

const props = defineProps<{
  /** Injected API client (tests); production uses the 04-04 contract. */
  api?: DashboardApi
  /** Injected events seam (tests); production wires `/api/core/events`. */
  events?: DashboardEventsConnection
  /** Injected preference store (tests); production uses the local adapter. */
  preferences?: PreferenceStore
}>()

const router = useRouterStore()
const viewport = useViewport()

/** Production wiring; tests inject their own events seam. */
const injectedEvents = props.events
const createdConnection = injectedEvents === undefined ? createCoreEventsConnection() : null
const eventsConnection: DashboardEventsConnection = injectedEvents ??
  createdConnection ?? {
    subscribe: () => () => {},
    onStateChange: () => () => {},
  }

const controllerOptions: UseDashboardOptions = { events: eventsConnection }
if (props.api !== undefined) controllerOptions.api = props.api
if (props.preferences !== undefined) controllerOptions.preferences = props.preferences

const controller = useDashboard(controllerOptions)

/** LAYOUT-011: open by default in regular/wide, overlay opt-in in compact. */
const panelOpen = ref(viewport.regime.value !== 'compact')
const compact = computed(() => viewport.regime.value === 'compact')
watch(
  () => viewport.regime.value,
  (regime) => {
    if (regime !== 'compact') panelOpen.value = true
  },
)

const connection = computed<ConnectionState>(() => {
  const state: CoreEventsConnectionState = controller.connectionState.value
  if (state === 'open') return 'connected'
  if (state === 'idle') return 'connected' // No transport injected (tests).
  if (state === 'connecting') return 'reconnecting'
  return 'disconnected'
})

function navigate(target: string): void {
  router.navigate(target)
}

function onActivate(item: DashboardFeedItem): void {
  if (item.link !== null) navigate(item.link)
}

onMounted(() => {
  controller.start()
  if (createdConnection !== null) {
    // Production only: open the single events WebSocket. A host without
    // WebSocket support (tests, sandboxed webviews) simply stays idle.
    try {
      createdConnection.client.connect()
    } catch {
      // Transport unavailable: the polling and GET reconciliation still work.
    }
  }
})
</script>

<template>
  <section
    class="dash"
    data-page="dashboard"
    data-search-target="dashboard"
    :aria-label="translate('nav.item.dashboard')"
  >
    <DashboardViewHeader
      :polling-seconds="controller.pollingSeconds.value"
      :stale="controller.stale.value"
      :refreshing="controller.refreshing.value"
      :offline="controller.lastRefreshFailed.value"
      :refresh-failed="controller.lastRefreshFailed.value"
      :last-updated-at="controller.lastUpdatedAt.value"
      :now-tick="controller.nowTick.value"
      :event-period="controller.eventPeriod.value"
      :event-category-filter="controller.eventCategoryFilter.value"
      @refresh="controller.refreshManually()"
      @update:polling-seconds="controller.setPolling($event)"
      @update:event-period="controller.setEventPeriod($event)"
      @update:event-category-filter="controller.setEventCategoryFilter($event)"
    />

    <DashboardMetrics
      :cards="controller.cards.value"
      :loading="controller.loading.value"
      :partial="controller.partial.value"
      @navigate="navigate"
    />

    <div class="dash__body">
      <div class="dash__main">
        <DashboardFeed
          :items="controller.filteredFeed.value"
          :loading="controller.loading.value"
          :error="controller.lastRefreshFailed.value"
          :zero-plugins="controller.zeroPlugins.value"
          :entering-ids="controller.enteringIds.value"
          @activate="onActivate"
          @retry="controller.refreshManually()"
          @install="navigate('/plugins')"
        />
      </div>

      <!-- LAYOUT-011: secondary 320 px panel, overlay in compact regimes. -->
      <DsSidePanel
        v-if="panelOpen"
        class="dash__panel"
        :open="true"
        :title="translate('dashboard.status.title')"
        side="right"
        :overlay="compact"
        @close="panelOpen = false"
      >
        <SystemStatusPanel
          :health="controller.health.value"
          :plugins="controller.pluginCounts.value"
          :connection="connection"
          :reconnect-attempts="controller.reconnectAttempts.value"
          :last-updated-at="controller.lastUpdatedAt.value"
          @navigate="navigate"
          @view-notifications="navigate('/notifications')"
        />
      </DsSidePanel>
    </div>
  </section>
</template>

<style scoped>
.dash {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  max-width: var(--orbit-layout-content-max);
  padding: var(--orbit-space-4);
  min-height: 0;
}

.dash__body {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-4);
  min-height: 0;
}

.dash__main {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

/* Wide/regular: static 320 px side panel next to the main zone (LAYOUT-011). */
.dash__body > :deep(.ds-side-panel) {
  position: static;
  flex: 0 0 var(--orbit-layout-panel-default);
  width: var(--orbit-layout-panel-default);
  box-shadow: none;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
}

/* Compact: the panel becomes an overlay above the feed (LAYOUT-011). */
.dash__body > :deep(.ds-side-panel--overlay) {
  position: fixed;
  flex-basis: auto;
  z-index: var(--orbit-z-panel);
}
</style>
