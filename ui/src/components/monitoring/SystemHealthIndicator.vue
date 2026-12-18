<script setup lang="ts">
/**
 * Global system-health indicator (CUI-202, CUI-207).
 *
 * One canonical Status Indicator + readable counts. It is a button: the
 * aggregate is always one click away from the `/monitoring` page that
 * explains it (CUI-106). The state is one of the nine canonical states only
 * (COLOR-STATE-003): `Degraded` never becomes a local tenth state.
 */
import { computed } from 'vue'

import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import type { FunctionalState } from '@/components/ds/types'
import { translate } from '@/i18n'

const props = withDefaults(
  defineProps<{
    state: FunctionalState
    label: string
    healthy?: number
    degraded?: number
    failed?: number
    /** Stale: the live stream is lost, the last values stay displayed. */
    stale?: boolean
  }>(),
  { healthy: 0, degraded: 0, failed: 0, stale: false },
)

const emit = defineEmits<{ open: [] }>()

const detail = computed(() =>
  translate('monitoring.indicator.detail', {
    healthy: props.healthy,
    degraded: props.degraded,
    failed: props.failed,
  }),
)
</script>

<template>
  <button
    type="button"
    class="health-indicator"
    :class="{ 'health-indicator--stale': props.stale }"
    :data-health-state="props.state"
    :data-stale="props.stale ? 'true' : 'false'"
    :aria-label="`${props.label} — ${detail}`"
    :title="detail"
    @click="emit('open')"
  >
    <DsStatusIndicator compact :state="props.state" :object="props.label" />
    <span class="health-indicator__label">{{ props.label }}</span>
    <span class="health-indicator__counts">{{ detail }}</span>
  </button>
</template>

<style scoped>
.health-indicator {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-control-md);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
  background: transparent;
  border: var(--orbit-border-width-hairline) solid transparent;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.health-indicator:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}

.health-indicator:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.health-indicator__label {
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}

.health-indicator__counts {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  font-variant-numeric: tabular-nums; /* TYPO-008 */
  color: var(--orbit-color-text-muted);
}

/* CONN-002: stale stays readable, it is never removed. */
.health-indicator--stale .health-indicator__counts {
  color: var(--orbit-color-feedback-warning-fg);
}
</style>
