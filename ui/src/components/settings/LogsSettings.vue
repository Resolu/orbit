<script setup lang="ts">
/**
 * Logs category (ui 14 §2, ui 12): global level and retention. The maximum log
 * size is not exposed by the 01-04 schema — the honest v1 note says so instead
 * of inventing a control the Core would ignore.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import type { SelectOption } from '@/components/ds/types'
import { useNumberSetting } from '@/composables/useNumberSetting'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'
import type { ConfigLogLevel } from '@/types/core-api'

import SettingMeta from './SettingMeta.vue'

const settings = useSettingsStore()

const levelOptions: SelectOption[] = [
  { value: 'debug', label: translate('settings.logs.level.debug') },
  { value: 'info', label: translate('settings.logs.level.info') },
  { value: 'warning', label: translate('settings.logs.level.warning') },
  { value: 'error', label: translate('settings.logs.level.error') },
  { value: 'critical', label: translate('settings.logs.level.critical') },
]

const levelModel = computed<string>({
  get: () => settings.draft.logs.level,
  set: (value) => {
    settings.draft.logs.level = value as ConfigLogLevel
  },
})

const {
  text: retentionText,
  error: retentionError,
  onInput: onRetentionInput,
} = useNumberSetting({
  path: 'logs.retention_days',
  get: () => settings.draft.logs.retention_days,
  apply: (value) => {
    settings.draft.logs.retention_days = value
  },
  min: 1,
  max: 3650,
  integer: true,
  message: translate('settings.validation.retention'),
})
</script>

<template>
  <div class="settings-section" data-section="logs">
    <h2 class="settings-section__title">{{ translate('settings.logs.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.logs.description') }}</p>

    <DsPanel :title="translate('settings.logs.retentionPanel.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="logs.level">
          <DsSelect
            v-model="levelModel"
            :label="translate('settings.logs.level.label')"
            :options="levelOptions"
          />
          <SettingMeta
            :description="translate('settings.logs.level.description')"
            :default-value="settings.defaults.logs.level"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
        <div class="settings-field" data-setting="logs.retention_days">
          <DsTextInput
            :model-value="retentionText"
            type="number"
            :label="translate('settings.logs.retention.label')"
            :error="retentionError"
            @update:model-value="onRetentionInput"
          />
          <SettingMeta
            :description="translate('settings.logs.retention.description')"
            :default-value="settings.defaults.logs.retention_days"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
      </div>
    </DsPanel>

    <DsAlert level="info" :description="translate('settings.logs.maxSize.unavailable')" />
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
.settings-section__fields {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.settings-field {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
</style>
