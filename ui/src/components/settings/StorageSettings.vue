<script setup lang="ts">
/**
 * Storage category (ui 14 §2): the resolved locations are read-only in v1.
 * The purge policy is not part of the 01-04 schema — the note is explicit
 * rather than showing a control that would have no effect.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'

const settings = useSettingsStore()

const locations = computed<KeyValueItem[]>(() => {
  const info = settings.systemInfo
  if (info === null) return []
  return [
    { label: translate('settings.storage.home'), value: info.home, mono: true, copyable: true },
    {
      label: translate('settings.storage.pluginsDir'),
      value: info.plugins_dir,
      mono: true,
      copyable: true,
    },
    {
      label: translate('settings.storage.configPath'),
      value: info.config_path || settings.configPath,
      mono: true,
      copyable: true,
    },
    {
      label: translate('settings.storage.dataDir'),
      value: `${info.home}/data`,
      mono: true,
      copyable: true,
    },
  ]
})

function reload(): void {
  void settings.loadSystemInfo()
}
</script>

<template>
  <div class="settings-section" data-section="storage">
    <h2 class="settings-section__title">{{ translate('settings.storage.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.storage.description') }}</p>

    <div v-if="settings.systemLoading" class="settings-section__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="32px" />
      <DsSkeleton variant="rect" height="32px" />
      <DsSkeleton variant="rect" height="32px" />
    </div>

    <DsErrorState
      v-else-if="settings.systemError"
      :title="translate('settings.storage.error.title')"
      :description="translate('settings.storage.error.description')"
      :retry-label="translate('ds.common.retry')"
      @retry="reload"
    >
      <template #detail>{{ settings.systemError }}</template>
    </DsErrorState>

    <DsPanel v-else :title="translate('settings.storage.locations.title')">
      <div class="settings-section__block">
        <DsKeyValueList :items="locations" />
        <DsButton
          variant="ghost"
          size="sm"
          @click="settings.loadSystemInfo()"
        >
          {{ translate('settings.storage.refresh') }}
        </DsButton>
      </div>
    </DsPanel>

    <DsAlert level="info" :description="translate('settings.storage.purge.unavailable')" />
  </div>
</template>

<style scoped>
.settings-section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.settings-section__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
}
.settings-section__description {
  margin: 0;
  color: var(--orbit-color-text-secondary);
}
.settings-section__block {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--orbit-space-3);
}
.settings-section__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
</style>
