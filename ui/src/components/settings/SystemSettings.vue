<script setup lang="ts">
/**
 * System category (ui 14 §2): read-only environment projection plus the two
 * system actions. The restart goes through the Core API (POST
 * /api/core/system/restart): the Core answers acceptation, then the CLI stops
 * gracefully and re-execs the process. Update checking is honest in v1 — the
 * endpoint reports `unavailable`, never a simulated update.
 */
import { computed, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'

const settings = useSettingsStore()

const restartOpen = ref(false)
const restartTarget = 'RESTART'

function formatUptime(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  const days = Math.floor(total / 86_400)
  const hours = Math.floor((total % 86_400) / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const secs = total % 60
  if (days > 0) return `${days}d ${hours}h ${minutes}m`
  if (hours > 0) return `${hours}h ${minutes}m ${secs}s`
  return `${minutes}m ${secs}s`
}

const items = computed<KeyValueItem[]>(() => {
  const info = settings.systemInfo
  if (info === null) return []
  return [
    {
      label: translate('settings.system.coreVersion'),
      value: info.core_version,
      mono: true,
    },
    { label: translate('settings.system.sdkVersion'), value: info.sdk_version, mono: true },
    {
      label: translate('settings.system.python'),
      value: `${info.python_version} (${info.implementation})`,
      mono: true,
    },
    {
      label: translate('settings.system.platform'),
      value: `${info.platform} / ${info.architecture}`,
      mono: true,
    },
    { label: translate('settings.system.home'), value: info.home, mono: true, copyable: true },
    {
      label: translate('settings.system.pluginsDir'),
      value: info.plugins_dir,
      mono: true,
      copyable: true,
    },
    {
      label: translate('settings.system.configPath'),
      value: info.config_path,
      mono: true,
      copyable: true,
    },
    {
      label: translate('settings.system.uptime'),
      value: formatUptime(info.uptime_seconds),
    },
  ]
})

const restartSupported = computed(() => settings.systemInfo?.restart_supported ?? false)

function openRestart(): void {
  settings.restartError = null
  restartOpen.value = true
}

function confirmRestart(): void {
  restartOpen.value = false
  void settings.restart()
}

function reload(): void {
  void settings.loadSystemInfo()
}

const updateMessage = computed(() => {
  const status = settings.updateStatus
  if (status === null) return ''
  if (status.status === 'unavailable') return status.message
  if (status.update_available) {
    return translate('settings.system.updates.available', {
      version: status.latest_version ?? '',
    })
  }
  return translate('settings.system.updates.upToDate', { version: status.current_version })
})
</script>

<template>
  <div class="settings-section" data-section="system">
    <h2 class="settings-section__title">{{ translate('settings.system.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.system.description') }}</p>

    <div v-if="settings.systemLoading" class="settings-section__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="32px" />
      <DsSkeleton variant="rect" height="32px" />
      <DsSkeleton variant="rect" height="32px" />
      <DsSkeleton variant="rect" height="32px" />
    </div>

    <DsErrorState
      v-else-if="settings.systemError"
      :title="translate('settings.system.error.title')"
      :description="translate('settings.system.error.description')"
      :retry-label="translate('ds.common.retry')"
      @retry="reload"
    >
      <template #detail>{{ settings.systemError }}</template>
    </DsErrorState>

    <template v-else>
      <DsPanel :title="translate('settings.system.environment.title')">
        <DsKeyValueList :items="items" />
      </DsPanel>

      <DsPanel :title="translate('settings.system.actions.title')">
        <div class="settings-section__block">
          <div class="settings-action">
            <div class="settings-action__text">
              <span class="settings-action__label">
                {{ translate('settings.system.updates.label') }}
              </span>
              <span class="settings-action__description">
                {{ translate('settings.system.updates.description') }}
              </span>
            </div>
            <DsButton
              variant="secondary"
              :loading="settings.updateChecking"
              @click="settings.checkUpdates()"
            >
              {{ translate('settings.system.updates.check') }}
            </DsButton>
          </div>
          <DsAlert
            v-if="settings.updateError"
            level="error"
            :description="settings.updateError"
          />
          <DsAlert
            v-else-if="settings.updateStatus"
            :level="settings.updateStatus.update_available ? 'success' : 'info'"
            :description="updateMessage"
          />

          <div class="settings-action">
            <div class="settings-action__text">
              <span class="settings-action__label">
                {{ translate('settings.system.restart.label') }}
              </span>
              <span class="settings-action__description">
                {{ translate('settings.system.restart.description') }}
              </span>
              <DsAlert
                v-if="!restartSupported"
                level="info"
                :description="translate('settings.system.restart.unavailable')"
              />
            </div>
            <DsButton
              variant="danger"
              :disabled="!restartSupported"
              @click="openRestart"
            >
              {{ translate('settings.system.restart.action') }}
            </DsButton>
          </div>
          <DsAlert
            v-if="settings.restartError"
            level="error"
            :description="settings.restartError"
          />
          <DsAlert
            v-else-if="settings.restartAccepted"
            level="warning"
            :title="translate('settings.system.restart.acceptedTitle')"
            :description="translate('settings.system.restart.acceptedMessage')"
          />
        </div>
      </DsPanel>
    </template>

    <DsConfirmationDialog
      :open="restartOpen"
      :title="translate('settings.system.restart.dialog.title')"
      :description="translate('settings.system.restart.dialog.description')"
      :confirm-label="translate('settings.system.restart.dialog.confirm')"
      :require-text="restartTarget"
      danger
      @confirm="confirmRestart"
      @cancel="restartOpen = false"
    />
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
  gap: var(--orbit-space-3);
}
.settings-section__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.settings-action {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  padding-block: var(--orbit-space-2);
  border-bottom: 1px solid var(--orbit-color-border-subtle);
}
.settings-action:last-of-type {
  border-bottom: none;
}
.settings-action__text {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
.settings-action__label {
  font-weight: var(--orbit-font-weight-medium);
}
.settings-action__description {
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-caption-size);
}
@media (max-width: 700px) {
  .settings-action {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
