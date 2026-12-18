<script setup lang="ts">
/**
 * Metric-cards zone (DASH-002): at most 6 cards on a responsive grid
 * (160 px floor, wrapping), one skeleton per card while loading (EMPTY-002)
 * and the partial badge when a source did not respond (EMPTY-007).
 */
import { computed } from 'vue'

import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { translate } from '@/i18n'
import type { MetricCardModel } from '@/services/dashboard-data'

import DashboardMetricCard from './DashboardMetricCard.vue'

const props = defineProps<{
  cards: MetricCardModel[]
  loading: boolean
  partial: { responded: number; failed: number; total: number; isPartial: boolean }
}>()

const emit = defineEmits<{ navigate: [target: string] }>()

const METRIC_CARD_COUNT = 6

const partialTooltip = computed(() =>
  translate('dashboard.partial.tooltip', {
    ok: props.partial.responded,
    total: props.partial.total,
  }),
)
</script>

<template>
  <section class="dash-metrics" :aria-label="translate('dashboard.metrics.label')">
    <div v-if="props.loading" class="dash-metrics__grid" aria-busy="true">
      <DsSkeleton
        v-for="index in METRIC_CARD_COUNT"
        :key="index"
        variant="rect"
        height="96px"
        :aria-label="translate('dashboard.metrics.label')"
      />
    </div>
    <template v-else>
      <!-- EMPTY-007: partial data is announced at the top of the zone. -->
      <DsTooltip v-if="props.partial.isPartial" :label="partialTooltip">
        <span class="dash-metrics__partial" role="status" :aria-label="partialTooltip" tabindex="0">
          <span class="dash-metrics__partial-dot" aria-hidden="true" />
          {{ partialTooltip }}
        </span>
      </DsTooltip>
      <div class="dash-metrics__grid">
        <DashboardMetricCard
          v-for="card in props.cards"
          :key="card.id"
          :card="card"
          :partial="card.sourceFailed"
          @navigate="emit('navigate', $event)"
        />
      </div>
    </template>
  </section>
</template>

<style scoped>
.dash-metrics {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.dash-metrics__grid {
  display: grid;
  /* DASH-002: 6 cards on one row in wide, wrapping at the 160 px floor. */
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: var(--orbit-space-4);
}

.dash-metrics__grid > * {
  min-width: 0;
}

/* DsTooltip wraps every card in a trigger span: stretch it to the cell. */
.dash-metrics__grid > :deep(.ds-tooltip-trigger) {
  display: flex;
  min-width: 0;
}

.dash-metrics__partial {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  align-self: flex-start;
  padding: var(--orbit-space-1) var(--orbit-space-2);
  border-radius: var(--orbit-radius-full);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
  background-color: var(--orbit-color-background-inset);
  cursor: help;
}

.dash-metrics__partial-dot {
  width: 8px;
  height: 8px;
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-state-unknown-dot);
}
</style>
