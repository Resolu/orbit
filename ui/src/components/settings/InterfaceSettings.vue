<script setup lang="ts">
/**
 * Interface category (ui 14 §2): local UI preferences, stored in the
 * `orbit.ui` namespace and applied by the shell. There is deliberately no
 * theme control in v1 (UI-DEC-V09) — the placeholder explains it.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'
import { UI_PREFERENCE_DEFAULTS, type UiLanguage } from '@/services/ui-preferences'

import SettingMeta from './SettingMeta.vue'

const settings = useSettingsStore()

const languageOptions: SelectOption[] = [
  { value: 'en', label: translate('settings.interface.language.en') },
]

const densityOptions: SelectOption[] = [
  { value: 'compact', label: translate('settings.interface.density.compact') },
  { value: 'default', label: translate('settings.interface.density.default') },
  { value: 'comfortable', label: translate('settings.interface.density.comfortable') },
]

const languageModel = computed<string>({
  get: () => settings.uiDraft.language,
  set: (value) => {
    settings.uiDraft.language = value as UiLanguage
  },
})

const densityModel = computed<string>({
  get: () => settings.uiDraft.density,
  set: (value) => {
    settings.uiDraft.density = value as 'compact' | 'default' | 'comfortable'
  },
})

const defaults = UI_PREFERENCE_DEFAULTS
</script>

<template>
  <div class="settings-section" data-section="interface">
    <h2 class="settings-section__title">{{ translate('settings.interface.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.interface.description') }}</p>

    <DsPanel :title="translate('settings.interface.appearance.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="ui.language">
          <DsSelect
            v-model="languageModel"
            :label="translate('settings.interface.language.label')"
            :options="languageOptions"
          />
          <SettingMeta
            :description="translate('settings.interface.language.description')"
            :default-value="defaults.language"
            doc="documentation/design-system/patterns/time-and-i18n.md"
          />
        </div>
        <div class="settings-field" data-setting="ui.density">
          <DsSelect
            v-model="densityModel"
            :label="translate('settings.interface.density.label')"
            :options="densityOptions"
          />
          <SettingMeta
            :description="translate('settings.interface.density.description')"
            :default-value="defaults.density"
            doc="documentation/design-system/patterns/data-density.md"
          />
        </div>
        <div class="settings-field" data-setting="ui.theme">
          <p class="settings-field__label">{{ translate('settings.interface.theme.label') }}</p>
          <DsAlert level="info" :description="translate('settings.interface.theme.placeholder')" />
          <SettingMeta doc="documentation/ui/19-open-questions.md (UI-DEC-V09)" />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.interface.behaviour.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="ui.logsFollow">
          <DsToggle
            v-model="settings.uiDraft.logsFollow"
            :label="translate('settings.interface.logsFollow.label')"
            :description="translate('settings.interface.logsFollow.description')"
          />
          <SettingMeta
            :default-value="defaults.logsFollow"
            doc="documentation/ui/12-logs.md §2 (DATA-005)"
          />
        </div>
        <div class="settings-field" data-setting="ui.virtualization">
          <DsToggle
            v-model="settings.uiDraft.virtualization"
            :label="translate('settings.interface.virtualization.label')"
            :description="translate('settings.interface.virtualization.description')"
          />
          <SettingMeta
            :default-value="defaults.virtualization"
            doc="documentation/design-system/components/tables.md (TABLE-001)"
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
.settings-field__label {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  color: var(--orbit-color-text-secondary);
}
</style>
