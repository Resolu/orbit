<script setup lang="ts">
/**
 * Global system indicator of the header (CUI-202, CUI-207).
 *
 * Aggregates the Core lifecycle state with the HealthMonitor summary served by
 * `GET /api/core/health`: a failed plugin wins, then a degraded one. The
 * mapping stays canonical (COLOR-STATE-003): `degraded` renders as `running`
 * plus an explicit warning label, never as a local tenth state. The indicator
 * is a button: it always leads to `/monitoring`, the page that explains it.
 */
import { computed } from 'vue'

import { translate, type TranslationKey } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'
import type { FunctionalState } from '@/components/ds/types'
import type { HealthSnapshot } from '@/types/shell'

const props = defineProps<{ snapshot: HealthSnapshot }>()
const emit = defineEmits<{ open: [] }>()

const coreState = computed<FunctionalState>(() => {
  switch (props.snapshot.status) {
    case 'running':
      return 'running'
    case 'starting':
      return 'pending'
    case 'stopping':
      return 'paused'
    case 'stopped':
      return 'offline'
    case 'failed':
      return 'failed'
    default:
      return 'unknown'
  }
})

const aggregate = computed(() => {
  const health = props.snapshot.pluginHealth ?? null
  const failed = health?.failed ?? 0
  const degraded = health?.degraded ?? 0
  if (failed > 0) return { state: 'failed' as FunctionalState, failed, degraded, warning: false }
  if (degraded > 0) return { state: coreState.value, failed, degraded, warning: true }
  return { state: coreState.value, failed, degraded, warning: false }
})

const label = computed(() => {
  if (aggregate.value.failed > 0) {
    return translate('header.health.failed', { count: aggregate.value.failed })
  }
  if (aggregate.value.degraded > 0) {
    return translate('header.health.degraded', { count: aggregate.value.degraded })
  }
  return translate(`status.${props.snapshot.status}` as TranslationKey)
})

const detail = computed(() => {
  const base = translate('status.detail', { count: props.snapshot.components.length })
  const health = props.snapshot.pluginHealth
  if (!health) return base
  return `${base} · ${translate('header.health.counts', {
    healthy: Math.max(0, health.tracked - health.degraded - health.failed),
    degraded: health.degraded,
    failed: health.failed,
  })}`
})

const iconName = computed<IconName>(() =>
  props.snapshot.status === 'unknown'
    ? 'statusUnknown'
    : props.snapshot.status === 'offline'
      ? 'statusOffline'
      : 'statusKnown',
)
</script>

<template>
  <!-- CUI-202: always rendered, `unknown` before the first measurement. -->
  <button
    type="button"
    class="system-status"
    role="status"
    aria-live="polite"
    :data-status="props.snapshot.status"
    :data-health-state="aggregate.state"
    :data-warning="aggregate.warning ? 'true' : 'false'"
    :aria-label="`${translate('status.label')} — ${label}`"
    :title="detail"
    @click="emit('open')"
  >
    <component :is="icon(iconName)" :size="ICON_SIZES.sm" aria-hidden="true" />
    <span class="system-status__label">{{ label }}</span>
  </button>
</template>

<style scoped>
.system-status {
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

.system-status:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}

.system-status:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.system-status[data-status='unknown'],
.system-status[data-status='offline'] {
  color: var(--orbit-color-text-muted);
}

/* CUI-501: a degraded health is a warning, not a new state. */
.system-status[data-warning='true'] {
  color: var(--orbit-color-feedback-warning-fg);
}

.system-status__label {
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}
</style>
