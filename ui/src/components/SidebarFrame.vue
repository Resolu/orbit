<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

const props = defineProps<{ collapsed: boolean }>()
const emit = defineEmits<{ toggle: [collapsed: boolean] }>()

const toggleLabel = computed(() =>
  translate(props.collapsed ? 'sidebar.expand' : 'sidebar.collapse'),
)
</script>

<template>
  <!-- LAYOUT-010: structural shell frame; navigation content is wired in 04-03. -->
  <nav
    class="sidebar-frame"
    :class="{ 'sidebar-frame--collapsed': props.collapsed }"
    :aria-label="translate('sidebar.label')"
    :data-collapsed="props.collapsed"
  >
    <div class="sidebar-frame__content"><slot name="navigation" /></div>

    <button
      class="sidebar-frame__toggle"
      type="button"
      :aria-label="toggleLabel"
      :aria-expanded="!props.collapsed"
      :title="toggleLabel"
      @click="emit('toggle', !props.collapsed)"
    >
      <component
        :is="icon(props.collapsed ? 'sidebarExpand' : 'sidebarCollapse')"
        :size="ICON_SIZES.md"
        aria-hidden="true"
      />
    </button>
  </nav>
</template>

<style scoped>
.sidebar-frame {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  width: var(--orbit-layout-sidebar-expanded);
  min-width: var(--orbit-layout-sidebar-expanded);
  height: 100%;
  background-color: var(--orbit-color-surface-primary);
  border-right: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  z-index: var(--orbit-z-sidebar);
}

.sidebar-frame--collapsed {
  width: var(--orbit-layout-sidebar-collapsed);
  min-width: var(--orbit-layout-sidebar-collapsed);
}

.sidebar-frame__content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.sidebar-frame__toggle {
  display: grid;
  place-items: center;
  width: var(--orbit-layout-control-lg);
  height: var(--orbit-layout-control-lg);
  margin: var(--orbit-space-2);
  color: var(--orbit-color-text-secondary);
  background-color: transparent;
  border: none;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}
</style>
