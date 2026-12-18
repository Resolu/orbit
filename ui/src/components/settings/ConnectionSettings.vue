<script setup lang="ts">
/**
 * Settings > Connection (OQ-05 / DEC-V23, API-AUTH-001).
 *
 * The loopback token is pasted here once per browser. It is stored in
 * `localStorage` (see `services/auth-token.ts`) and never displayed again:
 * the field is a password input, the status only says whether a token is
 * configured. Clearing it asks for confirmation (CONFIRM-001).
 */
import { computed, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import { translate } from '@/i18n'
import {
  authToken,
  clearAuthToken,
  hasEffectiveToken,
  setAuthToken,
} from '@/services/auth-token'
import { useSettingsStore } from '@/stores/settings'
import { useToastStore } from '@/stores/toasts'

const settings = useSettingsStore()
const toasts = useToastStore()

const draft = ref('')
const error = ref('')
const clearOpen = ref(false)

const configured = computed(() => hasEffectiveToken())
const fromBrowser = computed(() => authToken.value !== null)
const statusLabel = computed(() =>
  configured.value
    ? translate('settings.connection.status.configured')
    : translate('settings.connection.status.notConfigured'),
)
const sourceLabel = computed(() => {
  if (fromBrowser.value) return translate('settings.connection.source.browser')
  if (configured.value) return translate('settings.connection.source.injected')
  return translate('settings.connection.source.none')
})

function save(): void {
  if (!setAuthToken(draft.value)) {
    error.value = translate('settings.connection.validation.empty')
    return
  }
  draft.value = ''
  error.value = ''
  toasts.show({
    level: 'success',
    title: translate('settings.connection.saved.title'),
    message: translate('settings.connection.saved.message'),
  })
  // The rest of the page could not load without the token: retry it now.
  void settings.load()
  void settings.loadSystemInfo()
}

function requestClear(): void {
  clearOpen.value = true
}

function confirmClear(): void {
  clearAuthToken()
  clearOpen.value = false
  draft.value = ''
  error.value = ''
  toasts.show({
    level: 'info',
    title: translate('settings.connection.cleared.title'),
    message: translate('settings.connection.cleared.message'),
  })
}
</script>

<template>
  <div class="settings-section" data-section="connection">
    <h2 class="settings-section__title">{{ translate('settings.connection.title') }}</h2>
    <p class="settings-section__description">
      {{ translate('settings.connection.description') }}
    </p>

    <DsPanel :title="translate('settings.connection.token.title')">
      <div class="settings-section__fields">
        <div class="connection-status" role="status">
          <span class="connection-status__label">
            {{ translate('settings.connection.status.label') }}
          </span>
          <DsBadge
            :label="statusLabel"
            variant="status"
            :state="configured ? 'completed' : 'pending'"
            :truncate="false"
          />
          <span class="connection-status__source">{{ sourceLabel }}</span>
        </div>

        <div class="settings-field" data-setting="auth.loopback-token">
          <DsTextInput
            v-model="draft"
            type="password"
            :label="translate('settings.connection.token.label')"
            :hint="translate('settings.connection.token.hint')"
            :error="error"
            mono
          />
        </div>

        <div class="connection-actions">
          <DsButton variant="primary" :disabled="draft.trim() === ''" @click="save">
            {{ translate('settings.connection.save') }}
          </DsButton>
          <DsButton variant="secondary" :disabled="!configured" @click="requestClear">
            {{ translate('settings.connection.clear') }}
          </DsButton>
        </div>

        <DsAlert
          level="info"
          :title="translate('settings.connection.help.title')"
          :description="translate('settings.connection.help.description')"
        >
          <p class="connection-help">
            {{ translate('settings.connection.help.location') }}
          </p>
          <code class="connection-help__path">&lt;orbit-home&gt;/state/loopback-token</code>
          <p class="connection-help">
            {{ translate('settings.connection.help.permissions') }}
          </p>
        </DsAlert>
      </div>
    </DsPanel>

    <DsConfirmationDialog
      :open="clearOpen"
      :title="translate('settings.connection.clearDialog.title')"
      :description="translate('settings.connection.clearDialog.description')"
      :confirm-label="translate('settings.connection.clearDialog.confirm')"
      danger
      @confirm="confirmClear"
      @cancel="clearOpen = false"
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
.settings-section__fields {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.connection-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
}
.connection-status__label {
  font-weight: var(--orbit-font-weight-medium);
}
.connection-status__source {
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-caption-size);
}
.connection-actions {
  display: flex;
  gap: var(--orbit-space-2);
}
.connection-help {
  margin: 0;
}
.connection-help__path {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-caption-size);
}
</style>
