<script setup lang="ts">
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import SystemStatus from '@/components/SystemStatus.vue'
import type { HealthSnapshot } from '@/types/shell'

defineProps<{ health: HealthSnapshot }>()
</script>

<template>
  <!-- CUI-201: one search trigger + status + two empty slots, no destructive action. -->
  <header class="global-header">
    <div class="global-header__left">
      <slot name="breadcrumb">
        <span class="global-header__title">{{ translate('header.breadcrumb.default') }}</span>
      </slot>
    </div>

    <div class="global-header__right">
      <!-- SEARCH-001 slot only: the command palette is wired in 04-03, not here. -->
      <button
        class="global-header__search"
        type="button"
        :title="translate('header.search.hint')"
        :aria-label="translate('header.search')"
        data-slot="search"
      >
        <component :is="icon('search')" :size="ICON_SIZES.sm" aria-hidden="true" />
        <span>{{ translate('header.search') }}</span>
        <kbd class="global-header__shortcut">{{ translate('header.search.shortcut') }}</kbd>
      </button>

      <SystemStatus :snapshot="health" />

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
</style>
