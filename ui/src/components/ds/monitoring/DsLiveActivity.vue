<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'

const props = withDefaults(defineProps<{ active: boolean; paused?: boolean }>(), { paused: false })
const emit = defineEmits<{ toggle: [] }>()

const running = computed(() => props.active && !props.paused)
const state = computed(() => (props.paused ? 'idle' : running.value ? 'running' : 'paused'))
const label = computed(() =>
  props.paused
    ? translate('ds.status.paused')
    : running.value
      ? translate('ds.status.live')
      : translate('ds.status.idle'),
)
</script>

<template>
  <button
    type="button"
    class="ds-live"
    :class="{ 'ds-live--running': running }"
    :data-state="state"
    :aria-label="`${translate('ds.eventStream.title')}: ${label}`"
    :aria-pressed="props.paused ? 'true' : 'false'"
    :style="{
      '--orbit-color-state-dot': `var(--orbit-color-state-${state}-dot)`,
      '--orbit-color-state-text': `var(--orbit-color-state-${state}-text)`,
    }"
    @click="emit('toggle')"
  >
    <!-- LIVE-001/002: dot + pulse as reinforcement, always a text label and aria-label. -->
    <span class="ds-live__dot" aria-hidden="true" />
    <span>{{ label }}</span>
  </button>
</template>
