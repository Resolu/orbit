<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'

import DsSkeleton from '../data/DsSkeleton.vue'

const props = withDefaults(
  defineProps<{
    label?: string
    rows?: number
    compact?: boolean
    variant?: 'lines' | 'spinner'
  }>(),
  { label: '', rows: 5, compact: false, variant: 'lines' },
)
const text = computed(() => props.label || translate('ds.loading.title'))
</script>

<template>
  <div
    class="ds-state ds-state--loading"
    role="status"
    aria-live="polite"
    aria-busy="true"
    :aria-label="text"
  >
    <template v-if="props.variant === 'lines'">
      <DsSkeleton
        v-for="index in props.rows"
        :key="index"
        variant="text"
        :width="index === 1 ? '60%' : '100%'"
      />
    </template>
    <span v-else class="ds-state__icon" aria-hidden="true">
      <DsSkeleton variant="circle" width="var(--orbit-space-8)" height="var(--orbit-space-8)" />
    </span>
    <span class="ds-visually-hidden">{{ text }}</span>
  </div>
</template>
