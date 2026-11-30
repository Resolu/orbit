<script setup lang="ts">
import { computed } from 'vue'

import type { FunctionalState } from '../types'
import { stateDotVar, stateTextVar } from '../status'

const props = withDefaults(
  defineProps<{
    label: string
    variant?: 'neutral' | 'accent' | 'status' | 'mono'
    state?: FunctionalState
  }>(),
  { variant: 'neutral' },
)

const shown = computed(() =>
  props.label.length > 20 ? `${props.label.slice(0, 19)}…` : props.label,
)
const style = computed(() =>
  props.variant === 'status' && props.state
    ? {
        '--orbit-color-state-dot': stateDotVar(props.state),
        '--orbit-color-state-text': stateTextVar(props.state),
      }
    : undefined,
)
</script>

<template>
  <span
    class="ds-badge"
    :class="[`ds-badge--${props.variant}`, { 'ds-badge--status': props.variant === 'status' }]"
    :style="style"
    :title="props.label"
  >
    <slot name="icon" />
    {{ shown }}
  </span>
</template>
