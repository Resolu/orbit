<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { BannerKind } from '@/types/shell'

const props = defineProps<{ kind: BannerKind; count: number }>()

const startupMessage = computed(() =>
  translate(props.count === 1 ? 'banner.startup.one' : 'banner.startup.other', {
    count: props.count,
  }),
)
</script>

<template>
  <!-- UI 02 §2.1: exactly one banner; offline has priority over startup. -->
  <div
    v-if="props.kind === 'offline'"
    class="transverse-banner transverse-banner--offline"
    role="status"
  >
    <component :is="icon('offline')" :size="ICON_SIZES.sm" aria-hidden="true" />
    <span>{{ translate('banner.offline') }}</span>
    <button
      class="transverse-banner__remote-action"
      type="button"
      disabled
      :title="translate('banner.offline.tooltip')"
      :aria-label="translate('banner.offline.actions')"
    >
      {{ translate('banner.offline.actions') }}
    </button>
  </div>

  <div
    v-else-if="props.kind === 'startup'"
    class="transverse-banner transverse-banner--startup"
    role="status"
  >
    <component :is="icon('startup')" :size="ICON_SIZES.sm" aria-hidden="true" />
    <span>{{ startupMessage }}</span>
  </div>
</template>

<style scoped>
.transverse-banner {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-height: var(--orbit-layout-control-lg);
  padding: var(--orbit-space-2) var(--orbit-space-4);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
}

.transverse-banner--offline {
  color: var(--orbit-color-feedback-warning-fg);
  background-color: var(--orbit-color-feedback-warning-bg);
  border-color: var(--orbit-color-feedback-warning-border);
}

.transverse-banner--startup {
  color: var(--orbit-color-feedback-info-fg);
  background-color: var(--orbit-color-feedback-info-bg);
  border-color: var(--orbit-color-feedback-info-border);
}

.transverse-banner__remote-action {
  margin-inline-start: var(--orbit-space-2);
  height: var(--orbit-layout-control-sm);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-disabled);
  background-color: transparent;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-sm);
  cursor: not-allowed;
}
</style>
