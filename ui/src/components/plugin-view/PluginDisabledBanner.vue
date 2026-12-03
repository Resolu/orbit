<script setup lang="ts">
/**
 * Banner shown while the user is inside a page whose plugin has just been
 * deactivated or removed (CUI-1505, UI 15 §3): the view content is already
 * unmounted; the banner explains the situation and proposes the recovery
 * actions (back to the plugin catalogue, or to the plugin detail page).
 */
import { computed } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'

const props = defineProps<{
  pluginLabel: string
}>()

const emit = defineEmits<{ goPlugins: []; goDetail: []; goDashboard: [] }>()

const message = computed(() =>
  translate('pluginView.banner.disabled', { plugin: props.pluginLabel }),
)
</script>

<template>
  <div class="plugin-view-banner" role="status" aria-live="polite">
    <p class="plugin-view-banner__message">{{ message }}</p>
    <div class="plugin-view-banner__actions">
      <DsButton variant="secondary" size="sm" @click="emit('goDetail')">
        {{ translate('pluginView.banner.detail') }}
      </DsButton>
      <DsButton variant="ghost" size="sm" @click="emit('goDashboard')">
        {{ translate('pluginView.banner.dashboard') }}
      </DsButton>
    </div>
  </div>
</template>

<style scoped>
.plugin-view-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-3, 12px);
  padding: var(--orbit-space-3, 12px) var(--orbit-space-4, 16px);
  border: 1px solid var(--orbit-color-amber-400);
  border-radius: var(--orbit-radius-md, 8px);
  background: var(--orbit-color-amber-400);
  background-color: color-mix(in srgb, var(--orbit-color-amber-400) 12%, transparent);
}

.plugin-view-banner__message {
  margin: 0;
  color: var(--orbit-color-text-primary);
}
</style>
