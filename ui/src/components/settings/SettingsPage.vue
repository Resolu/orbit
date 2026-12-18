<script setup lang="ts">
/**
 * /settings page (prompt 04-11, ui 14, CUI-1401..1405).
 *
 * Core configuration + local UI preferences in one page, with a grouped
 * secondary navigation (deep-linkable through `/settings/<slug>`). Unsaved
 * work is protected before a category change (CUI-1402), every editable field
 * carries description/default/doc (CUI-1403) and system-wide settings carry
 * the "affects the whole system" badge (CUI-1404). Core writes always go
 * through the admin API; the UI never reads or writes `config/orbit.toml`.
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import { icon, ICON_SIZES } from '@/icons/registry'
import { translate } from '@/i18n'
import { SETTINGS_NAV_GROUPS, settingsCategory } from '@/services/settings'
import { useRouterStore } from '@/stores/router'
import { useSettingsStore } from '@/stores/settings'

import AboutSettings from './AboutSettings.vue'
import ConnectionSettings from './ConnectionSettings.vue'
import GeneralSettings from './GeneralSettings.vue'
import InterfaceSettings from './InterfaceSettings.vue'
import LogsSettings from './LogsSettings.vue'
import MonitoringSettings from './MonitoringSettings.vue'
import NotificationsSettings from './NotificationsSettings.vue'
import PluginsSettings from './PluginsSettings.vue'
import StorageSettings from './StorageSettings.vue'
import SystemSettings from './SystemSettings.vue'

const props = withDefaults(defineProps<{ category?: string }>(), { category: 'general' })

const settings = useSettingsStore()
const router = useRouterStore()

const CORE_CATEGORIES = new Set(['general', 'plugins', 'logs'])
const UI_CATEGORIES = new Set(['interface', 'notifications'])

const activeSlug = computed(() => settingsCategory(props.category)?.slug ?? 'general')
const unknownCategory = computed(() => settingsCategory(props.category) === undefined)
const lastSlug = ref(activeSlug.value)
const guardOpen = ref(false)
const resetOpen = ref(false)
const pendingSlug = ref<string | null>(null)
const leaveOpen = ref(false)
const pendingPath = ref<string | null>(null)
let removeGuard: (() => void) | null = null

const isCoreCategory = computed(() => CORE_CATEGORIES.has(activeSlug.value))
const isUiCategory = computed(() => UI_CATEGORIES.has(activeSlug.value))
// The connection settings are local to the browser: they must stay usable
// when the Core refuses every request (401 without a token).
const isConnectionCategory = computed(() => activeSlug.value === 'connection')
const showFooter = computed(() => isCoreCategory.value || isUiCategory.value)

const hasCurrentChanges = computed(() =>
  isCoreCategory.value ? settings.dirty || settings.hasFieldErrors : settings.uiDirty,
)
const saveDisabled = computed(
  () => !hasCurrentChanges.value || settings.hasFieldErrors || settings.saving,
)
const saving = computed(() => (isCoreCategory.value ? settings.saving : false))

const groups = computed(() =>
  SETTINGS_NAV_GROUPS.map((group) => ({
    ...group,
    items: group.categories
      .map((slug) => settingsCategory(slug))
      .filter((category): category is NonNullable<typeof category> => category !== undefined),
  })),
)

// CUI-1402: an external URL change (back button, palette) while the form is
// dirty is guarded too — the URL is put back on the current category until the
// user confirms.
watch(activeSlug, (next) => {
  if (next === lastSlug.value) return
  if (settings.isDirty) {
    pendingSlug.value = next
    router.setPath(`/settings/${lastSlug.value}`, { history: 'replace' })
    guardOpen.value = true
    return
  }
  lastSlug.value = next
})

onMounted(() => {
  // Keep an in-progress draft when the page is merely re-entered (the store
  // outlives the component); only the first visit loads the Core values.
  if (settings.snapshot === null && !settings.loading) void settings.load()
  if (settings.systemInfo === null && !settings.systemLoading) void settings.loadSystemInfo()
  // CUI-1402 also covers leaving the page (sidebar, palette, links).
  removeGuard = router.setGuard(guardExternalNavigation)
})

onUnmounted(() => {
  removeGuard?.()
  removeGuard = null
})

/** Leaving /settings with unsaved work asks first (CUI-1402). */
function guardExternalNavigation(next: string): boolean {
  if (!settings.isDirty) return true
  // Category changes inside the page are handled by `go` and the URL watcher.
  if (next.startsWith('/settings')) return true
  pendingPath.value = next
  leaveOpen.value = true
  return false
}

function confirmLeaveSettings(): void {
  const target = pendingPath.value
  settings.resetCoreDraft()
  settings.resetUiDraft()
  leaveOpen.value = false
  pendingPath.value = null
  if (target !== null) router.navigate(target)
}

function cancelLeaveSettings(): void {
  leaveOpen.value = false
  pendingPath.value = null
}

function go(slug: string): void {
  if (slug === activeSlug.value) return
  if (settings.isDirty) {
    pendingSlug.value = slug
    guardOpen.value = true
    return
  }
  lastSlug.value = slug
  router.navigate(`/settings/${slug}`)
}

function confirmLeave(): void {
  const slug = pendingSlug.value ?? activeSlug.value
  settings.resetCoreDraft()
  settings.resetUiDraft()
  guardOpen.value = false
  pendingSlug.value = null
  lastSlug.value = slug
  router.navigate(`/settings/${slug}`)
}

function cancelLeave(): void {
  guardOpen.value = false
  pendingSlug.value = null
}

function requestReset(): void {
  if (!hasCurrentChanges.value) return
  resetOpen.value = true
}

function confirmReset(): void {
  if (isCoreCategory.value) settings.resetCoreDraft()
  else settings.resetUiDraft()
  resetOpen.value = false
}

async function saveCurrent(): Promise<void> {
  if (isCoreCategory.value) await settings.save()
  else await settings.saveUi()
}

function reload(): void {
  void settings.load()
  if (settings.systemInfo === null) void settings.loadSystemInfo()
}

function openSystem(): void {
  go('system')
}
</script>

<template>
  <section class="settings" data-page="settings">
    <header class="settings__header">
      <div class="settings__heading">
        <h1 class="settings__title">{{ translate('settings.title') }}</h1>
        <p class="settings__description">{{ translate('settings.description') }}</p>
      </div>
      <div class="settings__state" aria-live="polite">
        <DsBadge
          v-if="settings.isDirty"
          :label="translate('settings.dirty.label')"
          variant="accent"
        />
      </div>
    </header>

    <div class="settings__layout">
      <nav class="settings__nav" :aria-label="translate('settings.nav.label')">
        <div v-for="group in groups" :key="group.id" class="settings-nav__group">
          <span class="settings-nav__group-label">{{ translate(group.labelKey) }}</span>
          <ul class="settings-nav__list">
            <li v-for="item in group.items" :key="item.slug">
              <button
                type="button"
                class="settings-nav__item"
                :class="{ 'settings-nav__item--active': item.slug === activeSlug }"
                :data-category="item.slug"
                :aria-current="item.slug === activeSlug ? 'page' : undefined"
                @click="go(item.slug)"
              >
                <component :is="icon(item.icon)" :size="ICON_SIZES.sm" aria-hidden="true" />
                <span>{{ translate(item.labelKey) }}</span>
              </button>
            </li>
          </ul>
        </div>
      </nav>

      <div class="settings__content">
        <ConnectionSettings v-if="isConnectionCategory" />

        <div v-else-if="settings.loading" class="settings__loading" aria-busy="true">
          <DsSkeleton variant="title" width="40%" />
          <DsSkeleton variant="rect" height="120px" />
          <DsSkeleton variant="rect" height="120px" />
          <DsSkeleton variant="rect" height="120px" />
        </div>

        <DsErrorState
          v-else-if="settings.loadError"
          :title="translate('settings.error.title')"
          :description="translate('settings.error.description')"
          :retry-label="translate('ds.common.retry')"
          @retry="reload"
        >
          <template #detail>{{ settings.loadError }}</template>
        </DsErrorState>

        <div v-else-if="unknownCategory" class="settings__unknown">
          <DsErrorState
            :title="translate('settings.unknownCategory.title')"
            :description="translate('settings.unknownCategory.description')"
            :retry="false"
          />
          <DsButton variant="secondary" @click="router.navigate('/settings/general')">
            {{ translate('settings.unknownCategory.back') }}
          </DsButton>
        </div>

        <template v-else>
          <DsAlert
            v-if="settings.restartRequiredFields.length > 0"
            level="warning"
            :title="translate('settings.restartRequired.title')"
          >
            <p class="settings__restart-text">
              {{ translate('settings.restartRequired.description') }}
            </p>
            <code class="settings__restart-fields">
              {{ settings.restartRequiredFields.join(', ') }}
            </code>
            <template #actions>
              <DsButton variant="secondary" size="sm" @click="openSystem">
                {{ translate('settings.restartRequired.action') }}
              </DsButton>
            </template>
          </DsAlert>

          <GeneralSettings v-if="activeSlug === 'general'" />
          <PluginsSettings v-else-if="activeSlug === 'plugins'" />
          <LogsSettings v-else-if="activeSlug === 'logs'" />
          <StorageSettings v-else-if="activeSlug === 'storage'" />
          <InterfaceSettings v-else-if="activeSlug === 'interface'" />
          <NotificationsSettings v-else-if="activeSlug === 'notifications'" />
          <MonitoringSettings v-else-if="activeSlug === 'monitoring'" />
          <SystemSettings v-else-if="activeSlug === 'system'" />
          <AboutSettings v-else-if="activeSlug === 'about'" />

          <DsAlert v-if="settings.saveError" level="error" :description="settings.saveError" />

          <footer v-if="showFooter" class="settings__footer">
            <span v-if="settings.hasFieldErrors" class="settings__validation" role="alert">
              {{ translate('settings.validation.fixBeforeSave') }}
            </span>
            <DsButton variant="secondary" :disabled="!hasCurrentChanges" @click="requestReset">
              {{ translate('settings.reset') }}
            </DsButton>
            <DsButton
              variant="primary"
              :disabled="saveDisabled"
              :loading="saving"
              @click="saveCurrent"
            >
              {{ translate('settings.save') }}
            </DsButton>
          </footer>
        </template>
      </div>
    </div>

    <DsConfirmationDialog
      :open="guardOpen"
      :title="translate('settings.guard.title')"
      :description="translate('settings.guard.description')"
      :confirm-label="translate('settings.guard.discard')"
      :cancel-label="translate('settings.guard.keep')"
      danger
      @confirm="confirmLeave"
      @cancel="cancelLeave"
    />

    <DsConfirmationDialog
      :open="resetOpen"
      :title="translate('settings.resetDialog.title')"
      :description="translate('settings.resetDialog.description')"
      :confirm-label="translate('settings.resetDialog.confirm')"
      @confirm="confirmReset"
      @cancel="resetOpen = false"
    />

    <DsConfirmationDialog
      :open="leaveOpen"
      :title="translate('settings.guard.title')"
      :description="translate('settings.guard.description')"
      :confirm-label="translate('settings.guard.discard')"
      :cancel-label="translate('settings.guard.keep')"
      danger
      @confirm="confirmLeaveSettings"
      @cancel="cancelLeaveSettings"
    />
  </section>
</template>

<style scoped>
.settings {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.settings__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--orbit-space-4);
}
.settings__title {
  margin: 0;
  font-size: var(--orbit-type-title-lg-size);
  line-height: var(--orbit-type-title-lg-line-height);
}
.settings__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-secondary);
}
.settings__layout {
  display: grid;
  grid-template-columns: minmax(180px, 220px) minmax(0, 1fr);
  gap: var(--orbit-space-5);
  align-items: start;
}
.settings__nav {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  position: sticky;
  top: 0;
}
.settings-nav__group {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
.settings-nav__group-label {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.settings-nav__list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.settings-nav__item {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  width: 100%;
  padding: var(--orbit-space-2) var(--orbit-space-3);
  border: 1px solid transparent;
  border-radius: var(--orbit-radius-sm);
  background: none;
  color: var(--orbit-color-text-secondary);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.settings-nav__item:hover {
  background: var(--orbit-color-surface-secondary);
  color: var(--orbit-color-text-primary);
}
.settings-nav__item--active {
  border-color: var(--orbit-color-border-default);
  background: var(--orbit-color-surface-secondary);
  color: var(--orbit-color-text-primary);
  font-weight: var(--orbit-font-weight-medium);
}
.settings-nav__item:focus-visible {
  outline: 2px solid var(--orbit-color-focus);
  outline-offset: 2px;
}
.settings__content {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  min-width: 0;
}
.settings__unknown {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--orbit-space-3);
}
.settings__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}
.settings__footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--orbit-space-3);
  padding-top: var(--orbit-space-3);
  border-top: 1px solid var(--orbit-color-border-subtle);
}
.settings__validation {
  margin-right: auto;
  color: var(--orbit-color-feedback-error-fg);
  font-size: var(--orbit-type-caption-size);
}
.settings__restart-text {
  margin: 0;
}
.settings__restart-fields {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-caption-size);
}
@media (max-width: 900px) {
  .settings__layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .settings__nav {
    position: static;
    flex-direction: row;
    gap: var(--orbit-space-3);
    overflow-x: auto;
    padding-bottom: var(--orbit-space-2);
  }
  .settings-nav__group {
    flex-direction: row;
    align-items: center;
    gap: var(--orbit-space-2);
  }
  .settings-nav__list {
    flex-direction: row;
  }
  .settings-nav__group-label {
    display: none;
  }
  .settings-nav__item {
    width: auto;
    white-space: nowrap;
  }
  .settings__footer {
    position: sticky;
    bottom: 0;
    background: var(--orbit-color-surface-primary);
    padding-block: var(--orbit-space-3);
  }
}
</style>
