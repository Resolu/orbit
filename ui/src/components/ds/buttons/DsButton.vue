<script setup lang="ts">
import { computed } from 'vue'

import { icon, ICON_SIZES } from '@/icons/registry'

import type { ButtonVariant, ControlSize } from '../types'

const props = withDefaults(
  defineProps<{
    variant?: ButtonVariant
    size?: ControlSize
    type?: 'button' | 'submit' | 'reset'
    disabled?: boolean
    /** BTN-005: spinner replaces the icon, the label never changes. */
    loading?: boolean
    block?: boolean
  }>(),
  {
    variant: 'secondary',
    size: 'md',
    type: 'button',
    disabled: false,
    loading: false,
    block: false,
  },
)

const emit = defineEmits<{ click: [event: MouseEvent] }>()

const inert = computed(() => props.disabled || props.loading)
const classes = computed(() => [
  'ds-button',
  `ds-button--${props.variant}`,
  `ds-button--${props.size}`,
  { 'ds-button--block': props.block, 'ds-button--loading': props.loading },
])

function onClick(event: MouseEvent): void {
  if (inert.value) {
    event.preventDefault()
    return
  }
  emit('click', event)
}
</script>

<template>
  <button
    :type="props.type"
    :class="classes"
    :disabled="props.disabled"
    :aria-disabled="props.loading ? 'true' : undefined"
    :aria-busy="props.loading ? 'true' : undefined"
    @click="onClick"
  >
    <span v-if="props.loading" class="ds-button__spinner" aria-hidden="true">
      <component :is="icon('loader')" :size="ICON_SIZES.sm" />
    </span>
    <span v-else-if="$slots.icon" class="ds-button__icon" aria-hidden="true">
      <slot name="icon" />
    </span>
    <span v-if="$slots.default" class="ds-button__label"><slot /></span>
  </button>
</template>
