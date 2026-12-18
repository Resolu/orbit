<script setup lang="ts">
/**
 * Error Boundary of a plugin view (CUI-1508, ERR-006, 03-06 §6).
 *
 * A descriptor failure, a component error or an unavailable service is
 * confined to the view zone: replacement screen with the localized
 * "<plugin> is not responding" message, the rest of the application stays
 * intact. Reload re-fetches the descriptor by GET (source of truth);
 * logs open the native Logs page (Core-owned surface, PLUGIN-API-001).
 */
import { computed } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import { translate } from '@/i18n'

const props = defineProps<{
  /** Display label of the plugin (localized when available). */
  pluginLabel: string
}>()

const emit = defineEmits<{ retry: []; openLogs: [] }>()

const title = computed(() => translate('pluginView.boundary.title', { plugin: props.pluginLabel }))
const description = computed(() => translate('pluginView.boundary.description'))
</script>

<template>
  <!-- aria-live: the transition to the boundary screen is announced (A11Y-009). -->
  <div class="plugin-view-boundary" role="alert" aria-live="polite">
    <DsErrorState
      :title="title"
      :description="description"
      :retry="true"
      :retry-label="translate('pluginView.boundary.retry')"
      @retry="emit('retry')"
    />
    <div class="plugin-view-boundary__actions">
      <DsButton variant="secondary" @click="emit('openLogs')">
        {{ translate('pluginView.boundary.logs') }}
      </DsButton>
    </div>
  </div>
</template>

<style scoped>
.plugin-view-boundary {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3, 12px);
}

.plugin-view-boundary__actions {
  display: flex;
  gap: var(--orbit-space-2, 8px);
}
</style>
