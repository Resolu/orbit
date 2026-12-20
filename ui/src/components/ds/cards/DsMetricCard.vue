<script setup lang="ts">
import { computed } from 'vue'

import { translate, type TranslationKey } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

import DsChart from '../data/DsChart.vue'

const props = withDefaults(
  defineProps<{
    label: string
    /** `null`/`undefined` means the metric is unavailable (METRIC-004). */
    value?: number | string | null
    unit?: string
    delta?: string | null
    deltaDirection?: 'up' | 'down' | 'neutral'
    /** Optional 15-09 sparkline (METRIC-003), values already validated. */
    sparkline?: number[]
    /** Optional functional state shown as a dot in the header. */
    status?: string
  }>(),
  {
    value: null,
    unit: '',
    delta: null,
    deltaDirection: 'neutral',
    sparkline: () => [],
    status: '',
  },
)

const missing = computed(
  () => props.value === null || props.value === undefined || props.value === '',
)
const display = computed(() => (missing.value ? '—' : String(props.value)))
const deltaGlyph = computed<IconName>(() =>
  props.deltaDirection === 'up'
    ? 'trendUp'
    : props.deltaDirection === 'down'
      ? 'trendDown'
      : 'minus',
)
const deltaLabel = computed(() => {
  if (props.delta === null) return ''
  if (props.deltaDirection === 'neutral') return translate('ds.metric.deltaNeutral')
  return translate(props.deltaDirection === 'up' ? 'ds.metric.deltaUp' : 'ds.metric.deltaDown', {
    value: props.delta,
  })
})

const statusLabel = computed(() => {
  if (props.status === '') return ''
  try {
    return translate(`ds.status.${props.status}` as TranslationKey)
  } catch {
    // Unknown status: keep the state name, never crash the card.
    return props.status
  }
})

const statusStyle = computed<Record<string, string> | undefined>(() =>
  props.status === '' || props.status === 'partial'
    ? undefined
    : { background: `var(--orbit-color-state-${props.status}-dot)` },
)
</script>

<template>
  <div class="ds-metric" :data-missing="missing ? 'true' : 'false'">
    <span class="ds-metric__header">
      <span class="ds-metric__label">{{ props.label }}</span>
      <span
        v-if="props.status"
        class="ds-metric__status"
        :data-state="props.status"
        :style="statusStyle"
        :title="statusLabel"
        :aria-label="statusLabel"
        role="img"
      ></span>
    </span>
    <span class="ds-metric__value-row">
      <span class="ds-metric__value" :class="{ 'ds-metric__value--missing': missing }">{{
        display
      }}</span>
      <span v-if="props.unit && !missing" class="ds-metric__unit">{{ props.unit }}</span>
      <span
        v-if="missing"
        class="ds-metric__missing-icon"
        :title="translate('ds.metric.unavailable')"
      >
        <component
          :is="icon('error')"
          :size="ICON_SIZES.sm"
          :aria-label="translate('ds.metric.unavailable')"
        />
      </span>
    </span>
    <span
      v-if="props.delta !== null"
      class="ds-metric__delta"
      :class="{
        'ds-metric__delta--up': props.deltaDirection === 'up',
        'ds-metric__delta--down': props.deltaDirection === 'down',
      }"
      :aria-label="deltaLabel"
    >
      <component :is="icon(deltaGlyph)" :size="ICON_SIZES.sm" aria-hidden="true" />
      <span>{{ props.delta }}</span>
    </span>
    <DsChart
      v-if="props.sparkline.length > 0"
      class="ds-metric__sparkline"
      variant="sparkline"
      :name="props.label"
      :series="[{ label: props.label, points: props.sparkline }]"
      :height="24"
      :table-fallback="false"
    />
  </div>
</template>
