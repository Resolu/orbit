<script setup lang="ts">
/**
 * General category (ui 14 §2): server identity, plugin defaults, event buffer
 * and log level/retention. The form is generated from the 01-04 schema values
 * loaded by the page (CUI-1401); `host`/`port`/`buffer`/timeouts carry the
 * "affects the whole system" badge (CUI-1404).
 */
import { computed } from 'vue'

import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import type { SelectOption } from '@/components/ds/types'
import { useNumberSetting } from '@/composables/useNumberSetting'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'
import type { ConfigLogLevel } from '@/types/core-api'

import SettingMeta from './SettingMeta.vue'

const settings = useSettingsStore()

const host = computed({
  get: () => settings.draft.server.host,
  set: (value: string) => {
    settings.draft.server.host = value
    settings.setFieldError(
      'server.host',
      value.trim() === '' ? translate('settings.validation.host') : '',
    )
  },
})

const {
  text: portText,
  error: portError,
  onInput: onPortInput,
} = useNumberSetting({
  path: 'server.port',
  get: () => settings.draft.server.port,
  apply: (value) => {
    settings.draft.server.port = value
  },
  min: 1,
  max: 65535,
  integer: true,
  message: translate('settings.validation.port'),
})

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

const {
  text: bufferText,
  error: bufferError,
  onInput: onBufferInput,
} = useNumberSetting({
  path: 'events.subscriber_buffer',
  get: () => settings.draft.events.subscriber_buffer,
  apply: (value) => {
    settings.draft.events.subscriber_buffer = value
  },
  min: 1,
  max: 1_000_000,
  integer: true,
  message: translate('settings.validation.buffer'),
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

const defaults = computed(() => settings.defaults)
</script>

<template>
  <div class="settings-section" data-section="general">
    <h2 class="settings-section__title">{{ translate('settings.general.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.general.description') }}</p>

    <DsPanel :title="translate('settings.general.server.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="server.host">
          <DsTextInput v-model="host" :label="translate('settings.general.host.label')" mono />
          <SettingMeta
            :description="translate('settings.general.host.description')"
            :default-value="defaults.server.host"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
            system-impact
          />
        </div>
        <div class="settings-field" data-setting="server.port">
          <DsTextInput
            :model-value="portText"
            type="number"
            :label="translate('settings.general.port.label')"
            :error="portError"
            mono
            @update:model-value="onPortInput"
          />
          <SettingMeta
            :description="translate('settings.general.port.description')"
            :default-value="defaults.server.port"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
            system-impact
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.general.behaviour.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="plugins.auto_activate">
          <DsToggle
            v-model="settings.draft.plugins.auto_activate"
            :label="translate('settings.general.autoActivate.label')"
            :description="translate('settings.general.autoActivate.description')"
          />
          <SettingMeta
            :default-value="defaults.plugins.auto_activate"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
        <div class="settings-field" data-setting="plugins.stop_timeout_seconds">
          <DsTextInput
            :model-value="stopTimeoutText"
            type="number"
            :label="translate('settings.general.stopTimeout.label')"
            :error="stopTimeoutError"
            @update:model-value="onStopTimeoutInput"
          />
          <SettingMeta
            :description="translate('settings.general.stopTimeout.description')"
            :default-value="defaults.plugins.stop_timeout_seconds"
            doc="documentation/architecture/06-plugin-lifecycle.md §4"
            system-impact
          />
        </div>
        <div class="settings-field" data-setting="events.subscriber_buffer">
          <DsTextInput
            :model-value="bufferText"
            type="number"
            :label="translate('settings.general.buffer.label')"
            :error="bufferError"
            @update:model-value="onBufferInput"
          />
          <SettingMeta
            :description="translate('settings.general.buffer.description')"
            :default-value="defaults.events.subscriber_buffer"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
            system-impact
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.general.logs.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="logs.level">
          <DsSelect
            v-model="levelModel"
            :label="translate('settings.general.logLevel.label')"
            :options="levelOptions"
          />
          <SettingMeta
            :description="translate('settings.general.logLevel.description')"
            :default-value="defaults.logs.level"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
        <div class="settings-field" data-setting="logs.retention_days">
          <DsTextInput
            :model-value="retentionText"
            type="number"
            :label="translate('settings.general.retention.label')"
            :error="retentionError"
            @update:model-value="onRetentionInput"
          />
          <SettingMeta
            :description="translate('settings.general.retention.description')"
            :default-value="defaults.logs.retention_days"
            doc="documentation/architecture/15-configuration-and-storage.md §2.1"
          />
        </div>
      </div>
    </DsPanel>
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
