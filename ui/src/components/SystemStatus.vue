<script setup lang="ts">
import { computed } from 'vue'

import { translate, type TranslationKey } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'
import type { HealthSnapshot } from '@/types/shell'

const props = defineProps<{ snapshot: HealthSnapshot }>()

const label = computed(() => translate(`status.${props.snapshot.status}` as TranslationKey))
const detail = computed(() =>
  translate('status.detail', { count: props.snapshot.components.length }),
)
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
  <div
    class="system-status"
    role="status"
    aria-live="polite"
    :data-status="props.snapshot.status"
    :aria-label="translate('status.label')"
    :title="detail"
  >
    <component :is="icon(iconName)" :size="ICON_SIZES.sm" aria-hidden="true" />
    <span class="system-status__label">{{ label }}</span>
  </div>
</template>

<style scoped>
.system-status {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-control-md);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
}

.system-status[data-status='unknown'],
.system-status[data-status='offline'] {
  color: var(--orbit-color-text-muted);
}

.system-status__label {
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
}
</style>
