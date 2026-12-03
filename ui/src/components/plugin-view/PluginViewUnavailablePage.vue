<script setup lang="ts">
/**
 * Host-provided replacement screen (UI 15 §5) shown instead of a plugin
 * view that cannot be rendered: plugin deactivated/removed (CUI-1505) or
 * load failure (Error Boundary variant is handled by the boundary itself).
 * This screen is independent from any descriptor — the plugin cannot
 * control what replaces its own unavailable view.
 */
import { computed } from 'vue'

import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import { translate } from '@/i18n'
import { iconNameFromName, type IconName } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    pluginLabel: string
    /** Why the view is gone: the plugin is disabled, or the view was removed. */
    reason?: 'disabled' | 'removed'
  }>(),
  { reason: 'removed' },
)

const emit = defineEmits<{ goPlugins: []; goDetail: [] }>()

const title = computed(() =>
  props.reason === 'disabled'
    ? translate('pluginView.unavailable.disabledTitle', { plugin: props.pluginLabel })
    : translate('pluginView.unavailable.removedTitle', { plugin: props.pluginLabel }),
)
const description = computed(() => translate('pluginView.unavailable.description'))
const icon = computed<IconName>(() => iconNameFromName('puzzle'))
</script>

<template>
  <section class="plugin-view-unavailable" data-page="plugin-view-unavailable">
    <DsEmptyState
      :title="title"
      :description="description"
      :icon="icon"
      :action-label="translate('pluginView.unavailable.action')"
      :primary-action="true"
      @action="emit('goPlugins')"
    />
    <div class="plugin-view-unavailable__detail">
      <DsEmptyState
        :title="translate('pluginView.unavailable.detailTitle')"
        :description="translate('pluginView.unavailable.detailDescription')"
        icon="settings"
        @action="emit('goDetail')"
      />
    </div>
  </section>
</template>

<style scoped>
.plugin-view-unavailable__detail {
  margin-top: var(--orbit-space-4, 16px);
}
</style>
