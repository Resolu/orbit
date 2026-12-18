<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    value?: number | null
    max?: number
    label?: string
    variant?: 'bar' | 'ring'
    failed?: boolean
    showLabel?: boolean
  }>(),
  { value: null, max: 100, label: '', variant: 'bar', failed: false, showLabel: true },
)

const indeterminate = computed(() => props.value === null || props.value === undefined)
const percent = computed(() => {
  if (indeterminate.value) return 0
  const value = Number(props.value)
  if (Number.isNaN(value) || props.max <= 0) return 0
  return Math.min(100, Math.max(0, (value / props.max) * 100))
})
const text = computed(() => props.label || translate('ds.progress.label'))
const ringSize = 24
const radius = (ringSize - 2.5) / 2
const circumference = 2 * Math.PI * radius
const dash = computed(() => (percent.value / 100) * circumference)
</script>

<template>
  <div
    v-if="props.variant === 'bar'"
    class="ds-progress"
    :class="{
      'ds-progress--indeterminate': indeterminate,
      'ds-progress--failed': props.failed,
    }"
  >
    <div
      class="ds-progress__track"
      role="progressbar"
      :aria-label="text"
      :aria-valuemin="0"
      :aria-valuemax="props.max"
      :aria-valuenow="indeterminate ? undefined : Number(props.value)"
      :aria-busy="indeterminate ? 'true' : undefined"
    >
      <div
        class="ds-progress__fill"
        :style="indeterminate ? undefined : { width: `${percent}%` }"
      />
    </div>
    <span v-if="props.failed" class="ds-progress__label">
      <component :is="icon('error')" :size="ICON_SIZES.sm" aria-hidden="true" />
      {{ translate('ds.progress.failed') }}
    </span>
    <span v-else-if="props.showLabel" class="ds-progress__label">
      {{ indeterminate ? translate('ds.progress.indeterminate') : `${Math.round(percent)}%` }}
    </span>
  </div>

  <span
    v-else
    class="ds-ring"
    role="progressbar"
    :aria-label="text"
    :aria-valuemin="0"
    :aria-valuemax="props.max"
    :aria-valuenow="indeterminate ? undefined : Number(props.value)"
    :aria-busy="indeterminate ? 'true' : undefined"
    :style="{ width: `${ringSize}px`, height: `${ringSize}px` }"
  >
    <svg
      class="ds-ring__circle"
      :width="ringSize"
      :height="ringSize"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <circle class="ds-ring__track" cx="12" cy="12" :r="radius" fill="none" stroke-width="2.5" />
      <circle
        class="ds-ring__fill"
        cx="12"
        cy="12"
        :r="radius"
        fill="none"
        stroke-width="2.5"
        :stroke-dasharray="`${dash} ${circumference}`"
        stroke-linecap="round"
      />
    </svg>
  </span>
</template>
