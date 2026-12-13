<script setup lang="ts">
/**
 * Plugins category (ui 14 §2, CUI-1405): global plugin settings only. No
 * plugin-specific setting is ever rendered here — the override entries link to
 * the plugin detail page, which owns its own generated configuration form.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { useNumberSetting } from '@/composables/useNumberSetting'
import { translate } from '@/i18n'
import { useRouterStore } from '@/stores/router'
import { useSettingsStore } from '@/stores/settings'

import SettingMeta from './SettingMeta.vue'

const settings = useSettingsStore()
const router = useRouterStore()

const pluginsDir = computed(() => settings.systemInfo?.plugins_dir ?? '')
const dataDir = computed(() => (settings.systemInfo ? `${settings.systemInfo.home}/data` : ''))
const overrides = computed(() => Object.keys(settings.draft.plugins.overrides))

const {
  text: stopTimeoutText,
  error: stopTimeoutError,
  onInput: onStopTimeoutInput,
} = useNumberSetting({
  path: 'plugins.stop_timeout_seconds',
  get: () => settings.draft.plugins.stop_timeout_seconds,
  apply: (value) => {
    settings.draft.plugins.stop_timeout_seconds = value
  },
  min: 0,
  max: 3600,
  integer: false,
  exclusiveMin: true,
  message: translate('settings.validation.stopTimeout'),
})

function openPlugins(): void {
  router.navigate('/plugins')
}

function openPlugin(pluginId: string): void {
  router.navigate(`/plugins/${encodeURIComponent(pluginId)}`)
}
</script>

<template>
  <div class="settings-section" data-section="plugins">
    <h2 class="settings-section__title">{{ translate('settings.plugins.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.plugins.description') }}</p>

    <DsPanel :title="translate('settings.plugins.directories.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="plugins.directory">
          <DsTooltip :label="translate('settings.plugins.pluginsDir.tooltip')">
            <DsTextInput
              :model-value="pluginsDir"
              :label="translate('settings.plugins.pluginsDir.label')"
              readonly
              mono
            />
          </DsTooltip>
          <SettingMeta
            :description="translate('settings.plugins.pluginsDir.description')"
            doc="documentation/architecture/15-configuration-and-storage.md §2"
          />
        </div>
        <div class="settings-field" data-setting="plugins.dataDir">
          <DsTooltip :label="translate('settings.plugins.dataDir.tooltip')">
            <DsTextInput
              :model-value="dataDir"
              :label="translate('settings.plugins.dataDir.label')"
              readonly
              mono
            />
          </DsTooltip>
          <SettingMeta
            :description="translate('settings.plugins.dataDir.description')"
            doc="documentation/architecture/15-configuration-and-storage.md §4"
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.plugins.behaviour.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="plugins.auto_activate">
          <DsToggle
            v-model="settings.draft.plugins.auto_activate"
            :label="translate('settings.plugins.autoActivate.label')"
            :description="translate('settings.plugins.autoActivate.description')"
          />
          <SettingMeta
            :default-value="settings.defaults.plugins.auto_activate"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
        <div class="settings-field" data-setting="plugins.stop_timeout_seconds">
          <DsTextInput
            :model-value="stopTimeoutText"
            type="number"
            :label="translate('settings.plugins.stopTimeout.label')"
            :error="stopTimeoutError"
            @update:model-value="onStopTimeoutInput"
          />
          <SettingMeta
            :description="translate('settings.plugins.stopTimeout.description')"
            :default-value="settings.defaults.plugins.stop_timeout_seconds"
            doc="documentation/architecture/06-plugin-lifecycle.md §4"
            system-impact
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.plugins.overrides.title')">
      <div class="settings-section__block">
        <p class="settings-section__description">
          {{ translate('settings.plugins.overrides.description') }}
        </p>
        <ul v-if="overrides.length > 0" class="settings-plugin-list">
          <li v-for="pluginId in overrides" :key="pluginId" class="settings-plugin-list__item">
            <code>{{ pluginId }}</code>
            <DsButton variant="ghost" size="sm" @click="openPlugin(pluginId)">
              {{ translate('settings.plugins.overrides.open') }}
            </DsButton>
          </li>
        </ul>
        <p v-else class="settings-section__muted">
          {{ translate('settings.plugins.overrides.empty') }}
        </p>
        <DsButton variant="secondary" size="sm" @click="openPlugins">
          {{ translate('settings.plugins.openPlugins') }}
        </DsButton>
      </div>
    </DsPanel>

    <DsAlert level="info" :description="translate('settings.plugins.noLocalSettings')" />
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
.settings-section__muted {
  margin: 0;
  color: var(--orbit-color-text-muted);
}
.settings-section__fields {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.settings-section__block {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--orbit-space-3);
}
.settings-field {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
.settings-plugin-list {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.settings-plugin-list__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-2);
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-sm);
}
@media (max-width: 700px) {
  .settings-plugin-list__item {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
