<script setup lang="ts">
import { computed } from 'vue'

import Breadcrumbs from '@/components/navigation/Breadcrumbs.vue'
import SystemStatus from '@/components/SystemStatus.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { formatShortcut, shortcutAria } from '@/services/shortcuts'
import type { BreadcrumbItem } from '@/types/navigation'
import type { HealthSnapshot } from '@/types/shell'

const props = withDefaults(
  defineProps<{
    health: HealthSnapshot
    breadcrumbs?: readonly BreadcrumbItem[]
  }>(),
  { breadcrumbs: () => [] },
)
const emit = defineEmits<{ search: []; help: []; navigate: [path: string] }>()

const paletteShortcut = computed(() => formatShortcut('mod+k'))
const paletteAria = computed(() => shortcutAria('mod+k'))
</script>

<template>
  <!-- CUI-201: one search trigger + status + two empty slots, no destructive action. -->
  <header class="global-header">
    <div class="global-header__left">
      <slot name="breadcrumb">
        <Breadcrumbs
          v-if="props.breadcrumbs.length > 0"
          :items="props.breadcrumbs"
          @navigate="emit('navigate', $event)"
        />
        <span v-else class="global-header__title">
          {{ translate('header.breadcrumb.default') }}
        </span>
      </slot>
    </div>

    <div class="global-header__right">
      <!-- SEARCH-001: the only global search entry point (header button + ⌘K). -->
      <button
        class="global-header__search"
        type="button"
        :title="translate('header.search.hint')"
        :aria-label="translate('header.search')"
        :aria-keyshortcuts="paletteAria"
        data-slot="search"
        @click="emit('search')"
      >
        <component :is="icon('search')" :size="ICON_SIZES.sm" aria-hidden="true" />
        <span>{{ translate('header.search') }}</span>
        <kbd class="global-header__shortcut">{{ paletteShortcut }}</kbd>
      </button>

      <SystemStatus :snapshot="health" @open="emit('navigate', '/monitoring')" />

      <button
        class="global-header__help"
        type="button"
        :title="translate('header.help')"
        :aria-label="translate('header.help')"
        aria-keyshortcuts="?"
        data-slot="help"
        @click="emit('help')"
      >
        <component :is="icon('help')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>

      <slot name="activities" />
      <slot name="notifications" />
    </div>
  </header>
</template>

<style scoped>
.global-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  height: var(--orbit-layout-header-height);
  min-height: var(--orbit-layout-header-height);
  padding-inline: var(--orbit-space-4);
  background-color: var(--orbit-color-surface-primary);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.global-header__left,
.global-header__right {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  min-width: 0;
}

.global-header__left {
  flex: 1;
}

.global-header__title {
  font-size: var(--orbit-type-title-sm-size);
  line-height: var(--orbit-type-title-sm-line-height);
  font-weight: var(--orbit-type-title-sm-weight);
  color: var(--orbit-color-text-primary);
}

.global-header__search {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-control-md);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  background-color: var(--orbit-color-background-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.global-header__shortcut {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  color: var(--orbit-color-text-muted);
}

.global-header__help {
  display: grid;
  place-items: center;
  width: var(--orbit-layout-control-md);
  height: var(--orbit-layout-control-md);
  color: var(--orbit-color-text-secondary);
  background: transparent;
  border: none;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.global-header__help:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}
</style>
