<script setup lang="ts">
/**
 * `/monitoring` page (prompt 10-02, UI 11).
 *
 * Anatomy of UI 11 §2: view header (search, severity/period/plugin filters,
 * global system indicator, refresh) — six metric cards (DASH-002) — the
 * incidents table with CUI-1101/1102 actions in the main zone and the
 * « Plugins » health side panel (480 px in wide, overlay in compact).
 *
 * It answers one question: "is everything fine, and if not, where and since
 * when?". It consumes the 10-01 reads and the 04-04 WebSocket, never invents
 * health data, renders « — » for missing measurements (MON-005) and keeps
 * every loaded datum when the stream is lost (CUI-1104).
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import { useViewport } from '@/composables/useViewport'
import {
  createMonitoringEventsSafely,
  useMonitoring,
  type MonitoringApi,
  type UseMonitoringOptions,
} from '@/composables/useMonitoring'
import { translate } from '@/i18n'
import { relativeTimestamp } from '@/services/monitoring'
import type { ConnectionState } from '@/components/ds/types'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { MonitoringEventsConnection } from '@/services/monitoring-events'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'

import IncidentTable from './IncidentTable.vue'
import MonitoringMetrics from './MonitoringMetrics.vue'
import MonitoringViewHeader from './MonitoringViewHeader.vue'
import PluginsHealthPanel from './PluginsHealthPanel.vue'

const props = defineProps<{
  /** Injected API client (tests); production uses the 10-01 contract. */
  api?: MonitoringApi
  /** Injected events seam (tests); production wires `/api/core/events`. */
  events?: MonitoringEventsConnection
}>()

/** Wide panel preference: 480 px by default (UI 11 §2), user-resizable. */
const PANEL_PREFERENCE_KEY = 'orbit.sidePanel.width.monitoring'
try {
  if (globalThis.localStorage?.getItem(PANEL_PREFERENCE_KEY) === null) {
    globalThis.localStorage?.setItem(PANEL_PREFERENCE_KEY, '480')
  }
} catch {
  // Storage unavailable: the panel keeps its 320 px default.
}

const router = useRouterStore()
const viewport = useViewport()
const toasts = useToastStore()

const createdEvents = props.events === undefined ? createMonitoringEventsSafely() : null
const eventsConnection = props.events ?? createdEvents ?? null

const options: UseMonitoringOptions = {}
if (props.api !== undefined) options.api = props.api
if (eventsConnection !== null) options.events = eventsConnection
const controller = useMonitoring(options)

const compact = computed(() => viewport.regime.value === 'compact')
const panelOpen = ref(viewport.regime.value !== 'compact')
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

const lastDataIso = computed(() =>
  controller.lastUpdatedAt.value === null
    ? ''
    : new Date(controller.lastUpdatedAt.value).toISOString(),
)

const staleDetail = computed(() => {
  const at = controller.lastUpdatedAt.value
  return at === null
    ? translate('monitoring.stale.never')
    : translate('monitoring.stale.lastData', {
        when: relativeTimestamp(new Date(at).toISOString(), controller.nowTick.value),
      })
})

const metricsLoading = computed(
  () => controller.healthLoading.value && controller.pluginsLoading.value,
)

const liveAnnouncement = computed(() => {
  const count = controller.enteringIncidentIds.value.size
  return count > 0 ? translate('monitoring.live.newIncidents', { count }) : ''
})

const reactivateTarget = ref<string | null>(null)

function navigate(target: string): void {
  router.navigate(target)
}

function openPlugin(pluginId: string): void {
  navigate(`/plugins/${encodeURIComponent(pluginId)}`)
}

function openLogs(): void {
  // The logs page has no deep-link filter yet (04-10): the cross link opens
  // the diagnostic view, never a modified plugin/log page (CUI-106).
  navigate('/logs')
}

function adjustPolicy(): void {
  navigate('/settings/monitoring')
}

function confirmReactivation(): void {
  const pluginId = reactivateTarget.value
  reactivateTarget.value = null
  if (pluginId === null) return
  void controller.reactivate(pluginId).then((accepted) => {
    if (accepted) {
      toasts.show({
        level: 'success',
        title: translate('monitoring.autoDisabled.reactivateAccepted'),
        message: pluginId,
      })
    } else {
      toasts.show({
        level: 'error',
        title: translate('monitoring.autoDisabled.reactivateFailed'),
        message: pluginId,
        critical: true,
      })
    }
  })
}

onMounted(() => {
  controller.start()
})

onUnmounted(() => {
  controller.stop()
})
</script>

<template>
  <section
    class="mon"
    data-page="monitoring"
    data-search-target="monitoring"
    :aria-label="translate('nav.item.monitoring')"
  >
    <MonitoringViewHeader
      :filters="controller.filters.value"
      :state="controller.aggregate.value.state"
      :healthy="controller.aggregate.value.healthy"
      :degraded="controller.aggregate.value.degraded"
      :failed="controller.aggregate.value.failed"
      :stale="controller.stale.value"
      :refreshing="controller.refreshing.value"
      :plugin-options="controller.pluginFilterOptions.value"
      :result-count="controller.incidentViews.value.length"
      :last-updated-at="controller.lastUpdatedAt.value"
      :now-tick="controller.nowTick.value"
      :refresh-failed="
        controller.healthError.value ||
        controller.incidentsError.value ||
        controller.pluginsError.value
      "
      @update:search="controller.setSearch"
      @update:severity="controller.setSeverity"
      @update:period="controller.setPeriod"
      @update:plugin="controller.setPlugin"
      @refresh="controller.refreshAll"
      @open-health="navigate('/monitoring')"
      @open-alerts="navigate('/notifications')"
      @toggle-panel="panelOpen = !panelOpen"
    />

    <!-- ERR-004: offline banner, the page stays usable with the last data. -->
    <DsAlert
      v-if="
        controller.healthError.value ||
        controller.incidentsError.value ||
        controller.pluginsError.value
      "
      level="warning"
      :title="translate('monitoring.offline.title')"
      :description="translate('monitoring.offline.description')"
    >
      <template #actions>
        <DsButton variant="secondary" size="sm" @click="controller.refreshAll()">
          {{ translate('monitoring.retry') }}
        </DsButton>
      </template>
    </DsAlert>

    <!-- CONN-001..003 / CUI-1104: connection state, then the stale banner
         (only while reconnecting: the disconnected case is already included). -->
    <template v-if="eventsConnection !== null">
      <DsConnectionStatus
        :status="connection"
        :attempts="{ current: controller.reconnectAttempts.value, max: 5 }"
        :last-data-at="lastDataIso"
      />
      <DsAlert
        v-if="controller.streamLost.value && connection === 'reconnecting'"
        level="info"
        :title="translate('monitoring.stale.title')"
        :description="staleDetail"
      />
    </template>

    <MonitoringMetrics
      :metrics="controller.metrics.value"
      :loading="metricsLoading"
      :partial="controller.partial.value"
    :partial-detail="translate('monitoring.partial.detail')"
      @navigate="navigate"
    />

    <div class="mon__body">
      <div class="mon__main">
        <IncidentTable
          :incidents="controller.incidentViews.value"
          :loading="controller.incidentsLoading.value"
          :error="controller.incidentsError.value"
          :entering-ids="controller.enteringIncidentIds.value"
          :selected-id="controller.selectedIncidentId.value"
          :reactivating="controller.reactivating.value"
          :reactivate-failed="controller.reactivateError.value"
          @retry="controller.refreshIncidents(true)"
          @toggle="controller.toggleIncident"
          @view-plugin="openPlugin"
          @view-logs="openLogs"
          @reactivate="reactivateTarget = $event"
          @adjust-policy="adjustPolicy"
        />
      </div>

      <div v-if="panelOpen" class="mon__panel">
        <DsSidePanel
          :open="true"
          :title="translate('monitoring.plugins.title')"
          side="right"
          :overlay="compact"
          :persist-key="PANEL_PREFERENCE_KEY"
          @close="panelOpen = false"
        >
          <PluginsHealthPanel
            :plugins="controller.plugins.value"
            :loading="controller.pluginsLoading.value"
            :error="controller.pluginsError.value"
            :now="controller.nowTick.value"
            @retry="controller.refreshPlugins()"
            @navigate="openPlugin"
          />
        </DsSidePanel>
      </div>
    </div>

    <!-- V-29: new incidents are announced, the animation is only a bonus. -->
    <p class="ds-visually-hidden" role="status" aria-live="polite" data-monitoring-live>
      {{ liveAnnouncement }}
    </p>

    <DsConfirmationDialog
      :open="reactivateTarget !== null"
      :title="translate('monitoring.autoDisabled.confirmTitle')"
      :description="
        translate('monitoring.autoDisabled.confirmDescription', {
          plugin: reactivateTarget ?? '',
        })
      "
      :confirm-label="translate('monitoring.autoDisabled.reactivate')"
      :danger="false"
      @confirm="confirmReactivation"
      @cancel="reactivateTarget = null"
    />
  </section>
</template>

<style scoped>
.mon {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  max-width: var(--orbit-layout-content-max);
  padding: var(--orbit-space-4);
  min-height: 0;
}

.mon__body {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-4);
  min-height: 0;
}

.mon__main {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.mon__panel {
  display: flex;
  flex: none;
}

/* Wide/regular: static side panel next to the incidents table (UI 11 §2). */
.mon__panel > :deep(.ds-side-panel) {
  position: static;
  flex: none;
  height: auto;
  box-shadow: none;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
}

/* Compact: the panel becomes an overlay above the table (DASH-001). */
.mon__panel > :deep(.ds-side-panel--overlay) {
  position: fixed;
  z-index: var(--orbit-z-panel);
}
</style>
