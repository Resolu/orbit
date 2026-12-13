<script setup lang="ts">
/**
 * One metric card of the monitoring page (DASH-002/003, METRIC-004).
 *
 * Pure display + navigation: the whole card is a single target (CARD-002).
 * A not-measurable value renders « — » with its explicit tooltip
 * (MON-005) — never 0, never an empty cell.
 */
import { computed } from 'vue'

import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { MonitoringMetric } from '@/services/monitoring'

const props = defineProps<{ metric: MonitoringMetric }>()
const emit = defineEmits<{ navigate: [target: string] }>()

const label = computed(() => translate(props.metric.labelKey))
const missing = computed(() => props.metric.value === null)
const missingTooltip = computed(() =>
  props.metric.missingTooltipKey === null ? '' : translate(props.metric.missingTooltipKey),
)
const accessibleName = computed(
  () => `${label.value}: ${missing.value ? missingTooltip.value || '—' : props.metric.value}`,
)
</script>

<template>
  <DsTooltip v-slot="{ tooltipId }" :label="missing ? missingTooltip : accessibleName">
    <a
      class="mon-metric"
      :href="props.metric.target"
      :aria-label="accessibleName"
      :aria-describedby="tooltipId"
      :data-metric="props.metric.id"
      :data-missing="missing ? 'true' : 'false'"
      @click.prevent="emit('navigate', props.metric.target)"
    >
      <span class="mon-metric__header">
        <span class="mon-metric__label">{{ label }}</span>
        <DsStatusIndicator compact :state="props.metric.status" :object="label" />
      </span>
      <span class="mon-metric__value-row">
        <span class="mon-metric__value" :class="{ 'mon-metric__value--missing': missing }">
          {{ missing ? '—' : props.metric.value }}
        </span>
        <span v-if="missing" class="mon-metric__missing" aria-hidden="true">
          <component :is="icon('error')" :size="ICON_SIZES.sm" />
        </span>
      </span>
      <span v-if="missing" class="mon-metric__hint">{{ missingTooltip }}</span>
    </a>
  </DsTooltip>
</template>

<style scoped>
.mon-metric {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  min-width: 160px; /* DASH-002: shrink floor before wrapping. */
  padding: var(--orbit-layout-card-padding);
  background-color: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
  color: inherit;
  text-decoration: none;
  cursor: pointer;
  flex: 1;
}

.mon-metric:hover {
  background-color: var(--orbit-color-surface-hover); /* SURF-004 / CARD-002. */
}

.mon-metric:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.mon-metric__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-2);
}

.mon-metric__label {
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-secondary);
}

.mon-metric__value-row {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.mon-metric__value {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-lg-size);
  line-height: var(--orbit-type-mono-lg-line-height);
  font-variant-numeric: tabular-nums; /* METRIC-001 / TYPO-008. */
  color: var(--orbit-color-text-primary);
}

.mon-metric__value--missing {
  color: var(--orbit-color-text-muted);
}

.mon-metric__missing {
  display: inline-flex;
  color: var(--orbit-color-text-muted);
}

.mon-metric__hint {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
</style>
