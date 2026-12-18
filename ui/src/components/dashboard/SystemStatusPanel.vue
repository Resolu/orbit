<script setup lang="ts">
/**
 * Side panel « État du système » (UI 04 §3.3, LAYOUT-011, 320 px).
 *
 * Secondary zone: Core / Plugins / API / MCP summary (Status Indicator,
 * CONN-001/002 — stale data is kept and announced, never erased) plus the
 * recent-notifications section whose page arrives in phase 09 (the « View
 * all » link targets the 04-03 placeholder). The page stays fully usable
 * without this panel.
 */
import { computed } from 'vue'

import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { coreHealthState, type PluginCounts } from '@/services/dashboard-data'
import type { GlobalHealthReport } from '@/types/core-api'
import type { ConnectionState } from '@/components/ds/types'

const props = withDefaults(
  defineProps<{
    health: GlobalHealthReport | null
    plugins: PluginCounts | null
    connection: ConnectionState
    reconnectAttempts: number
    lastUpdatedAt: number | null
  }>(),
  {},
)

const emit = defineEmits<{ navigate: [target: string]; viewNotifications: [] }>()

const coreState = computed(() =>
  props.health === null ? 'unknown' : coreHealthState(props.health.status),
)

const pluginsState = computed(() => {
  const counts = props.plugins
  if (counts === null) return 'unknown'
  if (counts.failed > 0) return 'failed'
  if (counts.active > 0) return 'running'
  return 'idle'
})

const pluginsLabel = computed(() => {
  const counts = props.plugins
  if (counts === null) return '—'
  return translate('dashboard.status.pluginsSummary', {
    active: counts.active,
    errors: counts.failed,
  })
})

const lastDataIso = computed(() =>
  props.lastUpdatedAt === null ? '' : new Date(props.lastUpdatedAt).toISOString(),
)
</script>

<template>
  <div class="dash-status">
    <DsConnectionStatus
      :status="props.connection"
      :attempts="{ current: props.reconnectAttempts, max: 5 }"
      :last-data-at="lastDataIso"
    />

    <dl class="dash-status__rows">
      <div class="dash-status__row" data-status-row="core">
        <dt class="dash-status__term">{{ translate('dashboard.status.core') }}</dt>
        <dd class="dash-status__detail">
          <DsStatusIndicator
            compact
            :state="coreState"
            :object="translate('dashboard.status.core')"
          />
        </dd>
      </div>
      <div class="dash-status__row" data-status-row="plugins">
        <dt class="dash-status__term">{{ translate('dashboard.status.plugins') }}</dt>
        <dd class="dash-status__detail">
          <DsStatusIndicator
            compact
            :state="pluginsState"
            :object="translate('dashboard.status.plugins')"
          />
          <span class="dash-status__text">{{ pluginsLabel }}</span>
        </dd>
      </div>
      <!-- Sources delivered in phases 07/08: unknown, never an error (AGENT-002). -->
      <div class="dash-status__row" data-status-row="api">
        <dt class="dash-status__term">{{ translate('dashboard.status.api') }}</dt>
        <dd class="dash-status__detail">
          <DsStatusIndicator compact state="unknown" :object="translate('dashboard.status.api')" />
          <span class="dash-status__text">—</span>
        </dd>
      </div>
      <div class="dash-status__row" data-status-row="mcp">
        <dt class="dash-status__term">{{ translate('dashboard.status.mcp') }}</dt>
        <dd class="dash-status__detail">
          <DsStatusIndicator compact state="unknown" :object="translate('dashboard.status.mcp')" />
          <span class="dash-status__text">—</span>
        </dd>
      </div>
    </dl>

    <section class="dash-status__notifications" :aria-label="translate('nav.item.notifications')">
      <div class="dash-status__notifications-header">
        <h3 class="dash-status__notifications-title">
          {{ translate('dashboard.notifications.title') }}
        </h3>
        <button
          type="button"
          class="dash-status__link"
          data-view-notifications
          @click="emit('viewNotifications')"
        >
          {{ translate('dashboard.notifications.viewAll') }}
          <component :is="icon('arrowRight')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </button>
      </div>
      <!-- Phase 09 delivers the data; until then it renders « — » (METRIC-004). -->
      <p class="dash-status__notifications-empty">—</p>
    </section>
  </div>
</template>

<style scoped>
.dash-status {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.dash-status__rows {
  margin: 0;
  display: flex;
  flex-direction: column;
}

.dash-status__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-2) 0;
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.dash-status__row:last-child {
  border-bottom: none;
}

.dash-status__term {
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-secondary);
}

.dash-status__detail {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  font-variant-numeric: tabular-nums;
}

.dash-status__text {
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.dash-status__notifications {
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  padding-top: var(--orbit-space-3);
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.dash-status__notifications-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-2);
}

.dash-status__notifications-title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-secondary);
}

.dash-status__link {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-1);
  padding: 0;
  border: none;
  background: none;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-link);
  cursor: pointer;
}

.dash-status__link:hover {
  text-decoration: underline;
}

.dash-status__link:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.dash-status__notifications-empty {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-muted);
}
</style>
