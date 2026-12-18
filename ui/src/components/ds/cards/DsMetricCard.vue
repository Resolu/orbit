<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    label: string
    /** `null`/`undefined` means the metric is unavailable (METRIC-004). */
    value?: number | string | null
    unit?: string
    delta?: string | null
    deltaDirection?: 'up' | 'down' | 'neutral'
  }>(),
  { value: null, unit: '', delta: null, deltaDirection: 'neutral' },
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
</script>

<template>
  <div class="ds-metric" :data-missing="missing ? 'true' : 'false'">
    <span class="ds-metric__label">{{ props.label }}</span>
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
  </div>
</template>
