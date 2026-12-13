<script setup lang="ts">
/**
 * Metric-cards zone of `/monitoring` (DASH-002: at most 6).
 *
 * Skeletons keep the final geometry while loading (EMPTY-002); a partial
 * source is announced, never hidden (EMPTY-007).
 */
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import { translate } from '@/i18n'
import type { MonitoringMetric } from '@/services/monitoring'

import MonitoringMetricCard from './MonitoringMetricCard.vue'

const props = withDefaults(
  defineProps<{
    metrics: MonitoringMetric[]
    loading: boolean
    partial?: boolean
    partialDetail?: string
  }>(),
  { partial: false, partialDetail: '' },
)
const emit = defineEmits<{ navigate: [target: string] }>()
</script>

<template>
  <section class="mon-metrics" :aria-label="translate('monitoring.metrics.label')">
    <div v-if="props.loading" class="mon-metrics__grid" aria-busy="true">
      <DsSkeleton
        v-for="index in 6"
        :key="index"
        variant="rect"
        height="96px"
        :aria-label="translate('monitoring.metrics.label')"
      />
    </div>
    <template v-else>
      <p v-if="props.partial" class="mon-metrics__partial" role="status">
        {{ props.partialDetail || translate('monitoring.partial.metrics') }}
      </p>
      <div class="mon-metrics__grid">
        <MonitoringMetricCard
          v-for="metric in props.metrics"
          :key="metric.id"
          :metric="metric"
          @navigate="emit('navigate', $event)"
        />
      </div>
    </template>
  </section>
</template>

<style scoped>
.mon-metrics {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.mon-metrics__grid {
  display: grid;
  /* DASH-002: 6 cards on one row in wide, wrapping at the 160 px floor. */
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: var(--orbit-space-4);
}

.mon-metrics__grid > * {
  min-width: 0;
}

/* DsTooltip wraps every card in a trigger span: stretch it to the cell. */
.mon-metrics__grid > :deep(.ds-tooltip-trigger) {
  display: flex;
  min-width: 0;
}

.mon-metrics__partial {
  margin: 0;
  align-self: flex-start;
  padding: var(--orbit-space-1) var(--orbit-space-2);
  border-radius: var(--orbit-radius-full);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
  background-color: var(--orbit-color-background-inset);
}
</style>
