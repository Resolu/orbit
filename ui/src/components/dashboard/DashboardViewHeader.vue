<script setup lang="ts">
/**
 * Dashboard view header (DASH-001): title — filters — actions, in that
 * order. Filters: event period + event type (UI 04 §2/§3.2). Actions:
 * freshness indicator « Updated Xs ago » (DASH-006), polling interval
 * (DASH-005, 5–300 s or off) and the always-available non-blocking manual
 * refresh (DASH-007), disabled with an explicit tooltip while offline
 * (ERR-004 / EMPTY-008).
 */
import { computed } from 'vue'

import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { EVENT_PERIODS, EVENT_CATEGORY_FILTERS, type EventPeriod } from '@/composables/useDashboard'
import { translate, type TranslationKey } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { SelectOption } from '@/components/ds/types'
import { formatAbsoluteTooltip } from '@/utils/time'

const props = withDefaults(
  defineProps<{
    pollingSeconds: number
    stale: boolean
    refreshing: boolean
    offline: boolean
    refreshFailed: boolean
    lastUpdatedAt: number | null
    nowTick: number
    eventPeriod: EventPeriod
    eventCategoryFilter: string
  }>(),
  {},
)

const emit = defineEmits<{
  refresh: []
  'update:pollingSeconds': [seconds: number]
  'update:eventPeriod': [period: EventPeriod]
  'update:eventCategoryFilter': [value: string]
}>()

const POLLING_CHOICES: readonly number[] = [0, 5, 15, 30, 60, 120, 300]

const pollingOptions = computed<SelectOption[]>(() =>
  POLLING_CHOICES.map((seconds) => ({
    value: String(seconds),
    label:
      seconds === 0
        ? translate('dashboard.polling.off')
        : translate('dashboard.polling.seconds', { seconds }),
  })),
)

const periodOptions = computed<SelectOption[]>(() =>
  EVENT_PERIODS.map((period) => ({
    value: period.value,
    label: translate(period.labelKey as TranslationKey),
  })),
)

const categoryOptions = computed<SelectOption[]>(() =>
  EVENT_CATEGORY_FILTERS.map((category) => ({
    value: category.value,
    label: translate(category.labelKey as TranslationKey),
  })),
)

const updatedLabel = computed(() => {
  // DASH-006 / COLOR-STATE-002: a failed refresh says so explicitly.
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

function onPollingChange(value: string): void {
  emit('update:pollingSeconds', Number(value))
}
</script>

<template>
  <div class="dash-header">
    <h1 class="dash-header__title">{{ translate('nav.item.dashboard') }}</h1>

    <div class="dash-header__filters">
      <DsSelect
        class="dash-header__filter"
        :label="translate('dashboard.filter.period')"
        :model-value="props.eventPeriod"
        :options="periodOptions"
        size="sm"
        @update:model-value="emit('update:eventPeriod', $event as EventPeriod)"
      />
      <DsSelect
        class="dash-header__filter"
        :label="translate('dashboard.filter.type')"
        :model-value="props.eventCategoryFilter"
        :options="categoryOptions"
        size="sm"
        @update:model-value="emit('update:eventCategoryFilter', $event)"
      />
    </div>

    <div class="dash-header__actions">
      <DsSelect
        class="dash-header__filter"
        :label="translate('dashboard.polling.label')"
        :model-value="String(props.pollingSeconds)"
        :options="pollingOptions"
        size="sm"
        @update:model-value="onPollingChange"
      />
      <span
        class="dash-header__updated"
        :class="{ 'dash-header__updated--stale': props.stale }"
        role="status"
        :title="updatedTooltip"
        :aria-label="updatedLabel"
        data-updated-indicator
        tabindex="0"
      >
        <span class="dash-header__updated-dot" aria-hidden="true" />
        {{ props.refreshing ? translate('dashboard.refreshing') : updatedLabel }}
      </span>
      <DsTooltip v-if="props.offline" :label="translate('dashboard.offline.refreshDisabled')">
        <DsIconButton
          :label="translate('dashboard.offline.refreshDisabled')"
          disabled
          :show-tooltip="false"
        >
          <component :is="icon('refresh')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </DsIconButton>
      </DsTooltip>
      <DsIconButton
        v-else
        :label="translate('dashboard.refresh')"
        :loading="props.refreshing"
        @click="emit('refresh')"
      >
        <component :is="icon('refresh')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </DsIconButton>
    </div>
  </div>
</template>

<style scoped>
.dash-header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-4);
  flex-wrap: wrap;
}

.dash-header__title {
  margin: 0;
  font-size: var(--orbit-type-title-xl-size);
  font-weight: var(--orbit-type-title-xl-weight);
  line-height: var(--orbit-type-title-xl-line-height);
}

.dash-header__filters,
.dash-header__actions {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.dash-header__actions {
  margin-left: auto; /* DASH-001: actions at the far right. */
}

.dash-header__filter {
  min-width: 140px;
}

.dash-header__updated {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
  cursor: help;
  white-space: nowrap;
}

.dash-header__updated-dot {
  width: 8px;
  height: 8px;
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-state-completed-dot);
}

/* DASH-006 / COLOR-STATE-002: stale data turns the indicator to warning. */
.dash-header__updated--stale {
  color: var(--orbit-color-feedback-warning-fg);
}

.dash-header__updated--stale .dash-header__updated-dot {
  background-color: var(--orbit-color-state-pending-dot);
}
</style>
