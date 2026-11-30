<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    variant?: 'text' | 'title' | 'circle' | 'rect'
    width?: string
    height?: string
  }>(),
  { variant: 'rect', width: '100%', height: '' },
)

const shape = computed(() => {
  if (props.variant === 'circle') return { width: props.width, height: props.height || props.width }
  if (props.variant === 'rect')
    return { width: props.width, height: props.height || 'var(--orbit-space-8)' }
  return { width: props.width }
})
</script>

<template>
  <span
    class="ds-skeleton"
    :class="[
      `ds-skeleton--${props.variant}`,
      { 'ds-skeleton--circle': props.variant === 'circle' },
    ]"
    :style="shape"
    aria-hidden="true"
  >
    <!-- SKEL-003: decorative per shape, the surrounding region announces "Loading". -->
  </span>
</template>
