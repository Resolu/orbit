<script setup lang="ts">
/**
 * View header of `/monitoring` (DASH-001, UI 11 §2): title, search, severity
 * and period filters, global system indicator and the always-available
 * refresh (DASH-007). The alerts entry point opens the notification centre.
 */
import { computed } from 'vue'

import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { IncidentFilters, IncidentPeriodFilter, IncidentSeverityFilter } from '@/services/monitoring'
import type { FunctionalState, SelectOption } from '@/components/ds/types'
import { formatAbsoluteTooltip } from '@/utils/time'

import SystemHealthIndicator from './SystemHealthIndicator.vue'

const props = withDefaults(
  defineProps<{
    filters: IncidentFilters
    state: FunctionalState
    healthy: number
    degraded: number
    failed: number
    stale: boolean
    refreshing: boolean
    pluginOptions: string[]
    resultCount: number
    lastUpdatedAt: number | null
    nowTick: number
    refreshFailed: boolean
  }>(),
  { pluginOptions: () => [] },
)

const emit = defineEmits<{
  'update:search': [value: string]
  'update:severity': [value: IncidentSeverityFilter]
  'update:period': [value: IncidentPeriodFilter]
  'update:plugin': [value: string]
  refresh: []
  openHealth: []
  openAlerts: []
  togglePanel: []
}>()

const severityOptions = computed<SelectOption[]>(() => [
  { value: 'all', label: translate('monitoring.filter.severity.all') },
  { value: 'degraded', label: translate('monitoring.filter.severity.degraded') },
  { value: 'failed', label: translate('monitoring.filter.severity.failed') },
  { value: 'restart', label: translate('monitoring.filter.severity.restart') },
  { value: 'auto-disable', label: translate('monitoring.filter.severity.autoDisable') },
])

const periodOptions = computed<SelectOption[]>(() => [
  { value: 'all', label: translate('monitoring.filter.period.all') },
  { value: '900', label: translate('monitoring.filter.period.15m') },
  { value: '3600', label: translate('monitoring.filter.period.1h') },
  { value: '86400', label: translate('monitoring.filter.period.24h') },
  { value: '604800', label: translate('monitoring.filter.period.7d') },
])

const pluginSelectOptions = computed<SelectOption[]>(() => [
  { value: 'all', label: translate('monitoring.filter.plugin.all') },
  ...props.pluginOptions.map((pluginId) => ({ value: pluginId, label: pluginId })),
])

/** DASH-006: freshness is mandatory and updates every second. */
const updatedLabel = computed(() => {
  if (props.refreshFailed) return translate('dashboard.updated.failed')
  if (props.lastUpdatedAt === null) return translate('dashboard.updated.never')
  const seconds = Math.max(0, Math.round((props.nowTick - props.lastUpdatedAt) / 1000))
  return translate('dashboard.updated', {
    when: translate(
      seconds < 10 ? 'ds.time.justNow' : seconds < 60 ? 'ds.time.secondsAgo' : 'ds.time.minutesAgo',
      { count: seconds < 10 ? 0 : seconds < 60 ? seconds : Math.floor(seconds / 60) },
    ),
  })
})

const updatedTooltip = computed(() =>
  props.lastUpdatedAt === null
    ? ''
    : formatAbsoluteTooltip(new Date(props.lastUpdatedAt).toISOString()),
)
</script>

<template>
  <div class="mon-header">
    <h1 class="mon-header__title">{{ translate('nav.item.monitoring') }}</h1>

    <div class="mon-header__filters">
      <DsSearchInput
        class="mon-header__search"
        :label="translate('monitoring.search.label')"
        :model-value="props.filters.search"
        :placeholder="translate('monitoring.search.placeholder')"
        :result-count="props.resultCount"
        @update:model-value="emit('update:search', $event)"
      />
      <DsSelect
        class="mon-header__filter"
        :label="translate('monitoring.filter.severity.label')"
        :model-value="props.filters.severity"
        :options="severityOptions"
        size="sm"
        @update:model-value="emit('update:severity', $event as IncidentSeverityFilter)"
      />
      <DsSelect
        class="mon-header__filter"
        :label="translate('monitoring.filter.period.label')"
        :model-value="props.filters.period"
        :options="periodOptions"
        size="sm"
        @update:model-value="emit('update:period', $event as IncidentPeriodFilter)"
      />
      <DsSelect
        class="mon-header__filter mon-header__filter--plugin"
        :label="translate('monitoring.filter.plugin.label')"
        :model-value="props.filters.plugin"
        :options="pluginSelectOptions"
        size="sm"
        @update:model-value="emit('update:plugin', $event)"
      />
    </div>

    <div class="mon-header__actions">
      <SystemHealthIndicator
        :state="props.state"
        :label="translate('monitoring.indicator.label')"
        :healthy="props.healthy"
        :degraded="props.degraded"
        :failed="props.failed"
        :stale="props.stale"
        @open="emit('openHealth')"
      />
      <span
        class="mon-header__updated"
        :class="{ 'mon-header__updated--stale': props.stale || props.refreshFailed }"
        role="status"
        :title="updatedTooltip"
        :aria-label="updatedLabel"
        data-updated-indicator
        tabindex="0"
      >
        <span class="mon-header__updated-dot" aria-hidden="true" />
        {{ props.refreshing ? translate('dashboard.refreshing') : updatedLabel }}
      </span>
      <DsIconButton
        :label="translate('monitoring.refresh')"
        :loading="props.refreshing"
        @click="emit('refresh')"
      >
        <component :is="icon('refresh')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </DsIconButton>
      <DsIconButton :label="translate('monitoring.alerts')" @click="emit('openAlerts')">
        <component :is="icon('notifications')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </DsIconButton>
      <DsIconButton :label="translate('monitoring.panel.toggle')" @click="emit('togglePanel')">
        <component :is="icon('plugins')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </DsIconButton>
    </div>
  </div>
</template>

<style scoped>
.mon-header {
  display: flex;
  align-items: flex-end;
  gap: var(--orbit-space-4);
  flex-wrap: wrap;
}

.mon-header__title {
  margin: 0;
  font-size: var(--orbit-type-title-xl-size);
  font-weight: var(--orbit-type-title-xl-weight);
  line-height: var(--orbit-type-title-xl-line-height);
}

.mon-header__filters,
.mon-header__actions {
  display: flex;
  align-items: flex-end;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.mon-header__actions {
  margin-left: auto; /* DASH-001: actions at the far right. */
}

.mon-header__search {
  min-width: 200px;
}

.mon-header__filter {
  min-width: 140px;
}

.mon-header__filter--plugin {
  min-width: 160px;
}

.mon-header__updated {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
  cursor: help;
  white-space: nowrap;
}

.mon-header__updated-dot {
  width: 8px;
  height: 8px;
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-state-completed-dot);
}

/* DASH-006 / COLOR-STATE-002: stale data turns the indicator to warning. */
.mon-header__updated--stale {
  color: var(--orbit-color-feedback-warning-fg);
}

.mon-header__updated--stale .mon-header__updated-dot {
  background-color: var(--orbit-color-state-pending-dot);
}
</style>
