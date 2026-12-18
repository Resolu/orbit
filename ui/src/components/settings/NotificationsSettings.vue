<script setup lang="ts">
/**
 * Notifications category (ui 14 §2, ui 13 §6): toast preferences. The values
 * are local UI preferences (`orbit.ui`); critical errors always stay until
 * dismissed and errors get at least the 8 s TOAST-002 floor regardless of the
 * chosen duration.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsCheckbox from '@/components/ds/forms/DsCheckbox.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsSlider from '@/components/ds/forms/DsSlider.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useNotificationsStore } from '@/stores/notifications'
import { useSettingsStore } from '@/stores/settings'
import { UI_PREFERENCE_DEFAULTS, type ToastMinLevel } from '@/services/ui-preferences'

import SettingMeta from './SettingMeta.vue'

const settings = useSettingsStore()
const notifications = useNotificationsStore()

const levelOptions: SelectOption[] = [
  { value: 'info', label: translate('settings.notifications.minLevel.info') },
  { value: 'warning', label: translate('settings.notifications.minLevel.warning') },
  { value: 'error', label: translate('settings.notifications.minLevel.error') },
  { value: 'critical', label: translate('settings.notifications.minLevel.critical') },
]

const minLevelModel = computed<string>({
  get: () => settings.uiDraft.toastMinLevel,
  set: (value) => {
    settings.uiDraft.toastMinLevel = value as ToastMinLevel
  },
})

const durationModel = computed<number>({
  get: () => settings.uiDraft.toastDurationSeconds,
  set: (value) => {
    settings.uiDraft.toastDurationSeconds = value
  },
})

const defaults = UI_PREFERENCE_DEFAULTS

/** Known sources = the live ones plus the already-disabled ones (union). */
const knownSources = computed(() => {
  const all = new Set<string>([
    ...notifications.sources,
    ...settings.uiDraft.notificationDisabledSources,
  ])
  return [...all].sort()
})

function sourceEnabled(source: string): boolean {
  return !settings.uiDraft.notificationDisabledSources.includes(source)
}

function toggleSource(source: string, enabled: boolean): void {
  const current = new Set(settings.uiDraft.notificationDisabledSources)
  if (enabled) current.delete(source)
  else current.add(source)
  settings.uiDraft.notificationDisabledSources = [...current]
}
</script>

<template>
  <div class="settings-section" data-section="notifications">
    <h2 class="settings-section__title">{{ translate('settings.notifications.title') }}</h2>
    <p class="settings-section__description">
      {{ translate('settings.notifications.description') }}
    </p>

    <DsPanel :title="translate('settings.notifications.toasts.title')">
      <div class="settings-section__fields">
        <div class="settings-field" data-setting="ui.toastsEnabled">
          <DsToggle
            v-model="settings.uiDraft.toastsEnabled"
            :label="translate('settings.notifications.enabled.label')"
            :description="translate('settings.notifications.enabled.description')"
          />
          <SettingMeta
            :default-value="defaults.toastsEnabled"
            doc="documentation/design-system/components/feedback.md (TOAST-001)"
          />
        </div>
        <div class="settings-field" data-setting="ui.toastDurationSeconds">
          <DsSlider
            v-model="durationModel"
            :label="translate('settings.notifications.duration.label')"
            :min="1"
            :max="10"
            :step="1"
            :format-value="(value: number) => translate('settings.notifications.duration.value', { seconds: value })"
          />
          <SettingMeta
            :description="translate('settings.notifications.duration.description')"
            :default-value="defaults.toastDurationSeconds"
            doc="documentation/design-system/components/feedback.md (TOAST-002)"
          />
        </div>
        <div class="settings-field" data-setting="ui.toastMinLevel">
          <DsSelect
            v-model="minLevelModel"
            :label="translate('settings.notifications.minLevel.label')"
            :options="levelOptions"
          />
          <SettingMeta
            :description="translate('settings.notifications.minLevel.description')"
            :default-value="defaults.toastMinLevel"
            doc="documentation/design-system/components/feedback.md (TOAST-002)"
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.notifications.level.title')">
      <p class="settings-section__description">
        {{ translate('settings.notifications.level.description') }}
      </p>
      <div class="settings-section__fields">
        <div
          v-for="level in (['info', 'success', 'warning', 'error'] as const)"
          :key="level"
          class="settings-field"
          :data-setting="`ui.toastLevels.${level}`"
        >
          <DsToggle
            v-model="settings.uiDraft.toastLevels[level]"
            :label="translate(`settings.notifications.level.${level}`)"
          />
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.notifications.sources.title')">
      <p class="settings-section__description">
        {{
          translate('settings.notifications.sources.description', {
            count: settings.uiDraft.notificationDisabledSources.length,
          })
        }}
      </p>
      <div v-if="knownSources.length === 0" class="settings-section__description">
        {{ translate('settings.notifications.sources.empty') }}
      </div>
      <div v-else class="settings-section__fields">
        <DsCheckbox
          v-for="source in knownSources"
          :key="source"
          :model-value="sourceEnabled(source)"
          :label="source"
          @update:model-value="toggleSource(source, $event)"
        />
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.notifications.display.title')">
      <div class="settings-section__fields">
        <DsToggle
          v-model="settings.uiDraft.criticalRequestModal"
          :label="translate('settings.notifications.criticalModal.label')"
          :description="translate('settings.notifications.criticalModal.description')"
        />
        <!-- CUI-1314: disabling is never silent, the parade is stated here. -->
        <DsAlert
          v-if="!settings.uiDraft.criticalRequestModal"
          level="warning"
          :description="translate('settings.notifications.criticalModal.parade')"
          data-testid="critical-modal-parade"
        />
        <DsToggle
          v-model="settings.uiDraft.notificationSound"
          :label="translate('settings.notifications.sound.label')"
          :description="translate('settings.notifications.sound.description')"
        />
        <DsToggle
          v-model="settings.uiDraft.notificationsGroupByDay"
          :label="translate('settings.notifications.groupByDay.label')"
        />
        <DsToggle
          v-model="settings.uiDraft.notificationsRelativeTime"
          :label="translate('settings.notifications.relativeTime.label')"
        />
      </div>
    </DsPanel>

    <DsAlert level="info" :description="translate('settings.notifications.criticalNote')" />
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
