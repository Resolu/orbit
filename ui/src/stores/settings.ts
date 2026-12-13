/**
 * Settings page state (prompt 04-11, ui 14, CUI-1401..1405).
 *
 * One source of truth for the page:
 *
 * - the **Core configuration** draft is a copy of the configured values read
 *   through the admin API; saving calls `PUT /api/core/config` (the Core
 *   validates and writes `config/orbit.toml` atomically — the UI never touches
 *   the file, CUI-1401);
 * - the **UI preferences** draft is local (LocalPreferenceStore, namespace
 *   `orbit.ui`) and separate from the Core configuration (prompt §6);
 * - validation errors are tracked per field path so the save button stays
 *   disabled while any inline error is visible (FORM-003).
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { translate } from '@/i18n'
import { CoreAdminApiClient, CoreApiError } from '@/services/core-api'
import {
  readUiPreferences,
  UI_PREFERENCE_DEFAULTS,
  writeUiPreferences,
  type UiPreferences,
} from '@/services/ui-preferences'
import { useShellStore } from '@/stores/shell'
import { useToastStore } from '@/stores/toasts'
import type {
  ConfigurationSnapshot,
  OrbitConfigPayload,
  SystemInfo,
  UpdateCheckResult,
} from '@/types/core-api'

/** Fallback matching the 01-04 schema defaults (only used before the first load). */
export const DEFAULT_ORBIT_CONFIG: OrbitConfigPayload = {
  schema_version: 1,
  server: { host: '127.0.0.1', port: 8420 },
  plugins: { auto_activate: true, stop_timeout_seconds: 20, overrides: {} },
  events: { subscriber_buffer: 1000 },
  logs: { level: 'info', retention_days: 14 },
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export const useSettingsStore = defineStore('settings', () => {
  const client = new CoreAdminApiClient({ tokenProvider: () => null })
  const toasts = useToastStore()
  const shell = useShellStore()

  const loading = ref(false)
  const loadError = ref<string | null>(null)
  const snapshot = ref<ConfigurationSnapshot | null>(null)
  const draft = ref<OrbitConfigPayload>(clone(DEFAULT_ORBIT_CONFIG))
  const saving = ref(false)
  const saveError = ref<string | null>(null)
  const restartRequiredFields = ref<string[]>([])
  const fieldErrors = ref<Record<string, string>>({})
  /** Bumped on every load/reset so textual field buffers resynchronise. */
  const revision = ref(0)

  const systemInfo = ref<SystemInfo | null>(null)
  const systemLoading = ref(false)
  const systemError = ref<string | null>(null)

  const updateStatus = ref<UpdateCheckResult | null>(null)
  const updateChecking = ref(false)
  const updateError = ref<string | null>(null)

  const restarting = ref(false)
  const restartAccepted = ref(false)
  const restartError = ref<string | null>(null)

  const uiDraft = ref<UiPreferences>(readUiPreferences())
  const uiSaved = ref<UiPreferences>(clone(uiDraft.value))

  const defaults = computed<OrbitConfigPayload>(
    () => snapshot.value?.defaults ?? DEFAULT_ORBIT_CONFIG,
  )
  const configPath = computed(() => snapshot.value?.config_path ?? '')

  const dirty = computed(
    () => JSON.stringify(draft.value) !== JSON.stringify(snapshot.value?.config ?? DEFAULT_ORBIT_CONFIG),
  )
  const uiDirty = computed(() => JSON.stringify(uiDraft.value) !== JSON.stringify(uiSaved.value))
  const hasFieldErrors = computed(() => Object.keys(fieldErrors.value).length > 0)
  // An inline-invalid field is unsaved work too: leaving the category must ask
  // before silently dropping what the user typed.
  const isDirty = computed(() => dirty.value || uiDirty.value || hasFieldErrors.value)
  const canSave = computed(
    () => (dirty.value || uiDirty.value) && !hasFieldErrors.value && !saving.value,
  )

  function errorMessage(error: unknown): string {
    if (error instanceof CoreApiError) {
      return error.requestId ? `${error.message} (${error.requestId})` : error.message
    }
    return error instanceof Error ? error.message : String(error)
  }

  async function load(): Promise<void> {
    loading.value = true
    loadError.value = null
    try {
      const result = await client.getConfiguration()
      snapshot.value = result
      draft.value = clone(result.config)
      // `restart_required_fields` from GET is the static list of settings the
      // Core consumes at construction time, not a pending restart: nothing is
      // reported as pending until this page saves a change.
      restartRequiredFields.value = []
      fieldErrors.value = {}
      revision.value += 1
    } catch (error) {
      loadError.value = errorMessage(error)
    } finally {
      loading.value = false
    }
  }

  async function loadSystemInfo(): Promise<void> {
    systemLoading.value = true
    systemError.value = null
    try {
      systemInfo.value = await client.getSystemInfo()
    } catch (error) {
      systemError.value = errorMessage(error)
    } finally {
      systemLoading.value = false
    }
  }

  async function save(): Promise<boolean> {
    if (!canSave.value) return false
    saving.value = true
    saveError.value = null
    try {
      const result = await client.updateConfiguration(clone(draft.value))
      const current = snapshot.value
      if (current !== null) {
        snapshot.value = { ...current, config: clone(result.config) }
      }
      draft.value = clone(result.config)
      // Pending restart is cumulative: a second save diff is computed against
      // the new file values, so earlier restart-required fields are kept.
      restartRequiredFields.value = Array.from(
        new Set([...restartRequiredFields.value, ...result.restart_required_fields]),
      )
      toasts.show({
        level: 'success',
        title: translate('settings.saved.title'),
        message: result.restart_required
          ? translate('settings.saved.restartRequired')
          : translate('settings.saved.message'),
      })
      return true
    } catch (error) {
      saveError.value = errorMessage(error)
      return false
    } finally {
      saving.value = false
    }
  }

  function resetCoreDraft(): void {
    draft.value = clone(snapshot.value?.config ?? DEFAULT_ORBIT_CONFIG)
    fieldErrors.value = {}
    saveError.value = null
    revision.value += 1
  }

  function setFieldError(path: string, message: string): void {
    if (message) fieldErrors.value = { ...fieldErrors.value, [path]: message }
    else {
      const next = { ...fieldErrors.value }
      delete next[path]
      fieldErrors.value = next
    }
  }

  async function saveUi(): Promise<boolean> {
    if (!uiDirty.value) return false
    writeUiPreferences(uiDraft.value)
    uiSaved.value = clone(uiDraft.value)
    // The shell owns the live density token switch (LAYOUT-014).
    shell.setDensity(uiDraft.value.density)
    toasts.show({
      level: 'success',
      title: translate('settings.saved.title'),
      message: translate('settings.ui.saved'),
    })
    return true
  }

  function resetUiDraft(): void {
    uiDraft.value = clone(uiSaved.value)
  }

  /** Restore the local defaults of a category (CUI-1404, confirmed by the page). */
  function resetUiToDefaults(): void {
    uiDraft.value = clone(UI_PREFERENCE_DEFAULTS)
  }

  async function checkUpdates(): Promise<void> {
    updateChecking.value = true
    updateError.value = null
    try {
      updateStatus.value = await client.checkUpdates()
    } catch (error) {
      updateError.value = errorMessage(error)
    } finally {
      updateChecking.value = false
    }
  }

  async function restart(): Promise<void> {
    restarting.value = true
    restartError.value = null
    restartAccepted.value = false
    try {
      const result = await client.restartCore()
      restartAccepted.value = result.accepted
      if (result.accepted) {
        toasts.show({
          level: 'info',
          title: translate('settings.system.restart.acceptedTitle'),
          message: translate('settings.system.restart.acceptedMessage'),
        })
      }
    } catch (error) {
      restartError.value = errorMessage(error)
    } finally {
      restarting.value = false
    }
  }

  return {
    loading,
    loadError,
    snapshot,
    draft,
    saving,
    saveError,
    restartRequiredFields,
    fieldErrors,
    revision,
    systemInfo,
    systemLoading,
    systemError,
    updateStatus,
    updateChecking,
    updateError,
    restarting,
    restartAccepted,
    restartError,
    uiDraft,
    uiSaved,
    defaults,
    configPath,
    dirty,
    uiDirty,
    isDirty,
    hasFieldErrors,
    canSave,
    load,
    loadSystemInfo,
    save,
    resetCoreDraft,
    setFieldError,
    saveUi,
    resetUiDraft,
    resetUiToDefaults,
    checkUpdates,
    restart,
  }
})
