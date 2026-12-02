<script setup lang="ts">
/**
 * `/plugins` page (prompt 04-06, CUI-501..503, CUI-207/208).
 *
 * Anatomy of UI 05 §2.1: header with the search field, the state/mode
 * filters and the primary « Install plugin » action — DsTable with the
 * CUI-501 state column — row action menu (⋯) where an unavailable action
 * is rendered **disabled with a tooltip**, never hidden (CUI-503), and
 * Uninstall comes last after a separator (MENU-003). Uninstall keeps the
 * data space by default (LC-008) and asks a DsConfirmationDialog.
 */
import { computed, onMounted, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsActionMenu from '@/components/ds/buttons/DsActionMenu.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { MenuItem, TableColumn } from '@/components/ds/types'
import { createCoreEventsConnection, usePlugins } from '@/composables/usePlugins'
import type { PluginsApi, PluginsEventsConnection } from '@/composables/usePlugins'
import type { InstallClient } from '@/services/core-api'
import { pluginStateView, type PluginActionKind } from '@/services/plugin-states'
import type { PluginRowModel } from '@/services/plugins-data'
import { PLUGIN_STATE_ORDER } from '@/services/plugins-data'
import type { PreferenceStore } from '@/services/preferences'
import { icon, ICON_SIZES } from '@/icons/registry'
import { translate } from '@/i18n'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'

import InstallPluginDialog from './InstallPluginDialog.vue'

const props = defineProps<{
  /** Injected API client (tests); production uses the 04-04 contract. */
  api?: PluginsApi
  /** Injected events seam (tests); production wires `/api/core/events`. */
  events?: PluginsEventsConnection
  /** Injected preference store (tests); production uses the local adapter. */
  preferences?: PreferenceStore
}>()

const router = useRouterStore()
const navigation = useNavigationStore()
const highlighted = computed(() => navigation.lastHighlight === 'plugins')

const injectedEvents = props.events
const createdConnection = injectedEvents === undefined ? createCoreEventsConnection() : null
const eventsConnection: PluginsEventsConnection = injectedEvents ??
  createdConnection ?? { subscribe: () => () => {}, onStateChange: () => () => {} }

const controllerOptions: Parameters<typeof usePlugins>[0] = { events: eventsConnection }
if (props.api !== undefined) controllerOptions.api = props.api
if (props.preferences !== undefined) controllerOptions.preferences = props.preferences
const controller = usePlugins(controllerOptions)

const installClient = computed<InstallClient | undefined>(() =>
  props.api === undefined ? undefined : (props.api as unknown as InstallClient),
)

/** Slot rows are `Record<string, unknown>`; the rows come from our model. */
function rowOf(value: unknown): PluginRowModel {
  return value as PluginRowModel
}

const installOpen = ref(false)
const uninstallTarget = ref<PluginRowModel | null>(null)
/** Id of the row whose ⋯ menu is open (one menu at a time, MENU-002). */
const openMenuFor = ref<string | null>(null)

const COLUMNS: TableColumn[] = [
  { key: 'label', label: translate('plugins.list.column.name'), sortable: true },
  {
    key: 'version',
    label: translate('plugins.list.column.version'),
    priority: 'secondary',
    mono: true,
  },
  { key: 'state', label: translate('plugins.list.column.state'), sortable: true },
  { key: 'mode', label: translate('plugins.list.column.mode'), priority: 'secondary' },
  {
    key: 'description',
    label: translate('plugins.list.column.description'),
    priority: 'secondary',
  },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

const stateOptions = computed(() => [
  { value: 'all', label: translate('plugins.list.filter.all') },
  ...PLUGIN_STATE_ORDER.filter((state) => controller.availableStates.value.includes(state)).map(
    (state) => ({ value: state, label: translate(pluginStateView(state).labelKey) }),
  ),
])

const modeOptions = computed(() => [
  { value: 'all', label: translate('plugins.list.filter.all') },
  ...controller.availableModes.value.map((mode) => ({ value: mode, label: mode })),
])

const hasRows = computed(() => controller.visibleRows.value.length > 0)

function openDetail(row: PluginRowModel): void {
  router.navigate(`/plugins/${encodeURIComponent(row.id)}`)
}

/** CUI-503: an unavailable action is disabled with an explanatory tooltip. */
function actionDisabled(action: PluginActionKind, row: PluginRowModel): boolean {
  return !controller.isRowActionAvailable(action, row)
}

function rowMenuHint(row: PluginRowModel): string | null {
  const view = pluginStateView(row.state)
  if (view.transitioning) return translate('plugins.list.transitionTooltip')
  const blocked = (['activate', 'deactivate', 'stop', 'resume'] as const).every((action) =>
    actionDisabled(action, row),
  )
  if (!blocked) return null
  return translate('plugins.list.stateTooltip', {
    state: translate(view.labelKey).toLowerCase(),
  })
}

function actionApi():
  | (PluginsApi & {
      activate?(id: string): Promise<unknown>
      deactivate?(id: string): Promise<unknown>
      stop?(id: string): Promise<unknown>
      resume?(id: string): Promise<unknown>
      uninstall?(id: string): Promise<unknown>
    })
  | null {
  return props.api as PluginsApi & {
    activate?(id: string): Promise<unknown>
    deactivate?(id: string): Promise<unknown>
    stop?(id: string): Promise<unknown>
    resume?(id: string): Promise<unknown>
    uninstall?(id: string): Promise<unknown>
  }
}

async function callAction(
  action: 'activate' | 'deactivate' | 'stop' | 'resume',
  row: PluginRowModel,
): Promise<void> {
  const method = actionApi()?.[action]?.bind(actionApi())
  if (method === undefined) return
  try {
    // 202 accepted: the outcome arrives as a WS `state.changed` update.
    await method(row.id)
  } catch {
    // A refused action leaves the state unchanged; no crash crosses here.
  }
}

function onUninstallConfirmed(): void {
  const row = uninstallTarget.value
  uninstallTarget.value = null
  if (row === null) return
  void actionApi()?.uninstall?.(row.id)
}

function onInstalled(): void {
  installOpen.value = false
  void controller.refresh()
}

function rowItems(row: PluginRowModel): MenuItem[] {
  const item = (
    id: string,
    labelKey: Parameters<typeof translate>[0],
    action: PluginActionKind,
  ): MenuItem => ({
    id,
    label: translate(labelKey),
    disabled: actionDisabled(action, row),
  })
  return [
    { id: 'detail', label: translate('plugins.list.action.viewDetail') },
    { id: 'logs', label: translate('plugins.list.action.viewLogs') },
    item('activate', 'plugins.list.action.activate', 'activate'),
    item('deactivate', 'plugins.list.action.deactivate', 'deactivate'),
    item('stop', 'plugins.list.action.stop', 'stop'),
    item('resume', 'plugins.list.action.resume', 'resume'),
    {
      id: 'uninstall',
      label: translate('plugins.list.action.uninstall'),
      danger: true,
      separatorBefore: true,
      disabled: row.state === 'uninstalled_data' || row.state === 'absent',
    },
  ]
}

function onMenuSelect(item: MenuItem, row: PluginRowModel): void {
  openMenuFor.value = null
  switch (item.id) {
    case 'detail':
    case 'logs':
      openDetail(row)
      break
    case 'activate':
      void callAction('activate', row)
      break
    case 'deactivate':
      void callAction('deactivate', row)
      break
    case 'stop':
      void callAction('stop', row)
      break
    case 'resume':
      void callAction('resume', row)
      break
    case 'uninstall':
      uninstallTarget.value = row
      break
  }
}

onMounted(() => {
  controller.start()
  if (createdConnection !== null) {
    try {
      createdConnection.client.connect()
    } catch {
      // Transport unavailable: the GET list still works.
    }
  }
})
</script>

<template>
  <section
    class="plugins"
    :class="{
      'orbit-search-highlight': highlighted,
      'orbit-search-selected': highlighted,
    }"
    data-page="plugins"
    data-search-target="plugins"
    :aria-label="translate('plugins.list.title')"
  >
    <header class="plugins__header">
      <h1 class="plugins__title">{{ translate('plugins.list.title') }}</h1>
      <div class="plugins__controls">
        <DsSearchInput
          v-model="controller.searchTerm.value"
          class="plugins__search"
          :label="translate('plugins.list.search')"
          :placeholder="translate('plugins.list.searchPlaceholder')"
          :result-count="controller.visibleRows.value.length"
          @search="controller.searchTerm.value = $event"
        />
        <DsSelect
          v-model="controller.stateFilter.value"
          class="plugins__filter"
          :label="translate('plugins.list.filter.state')"
          :options="stateOptions"
        />
        <DsSelect
          v-model="controller.modeFilter.value"
          class="plugins__filter"
          :label="translate('plugins.list.filter.mode')"
          :options="modeOptions"
        />
        <DsButton
          class="plugins__install"
          variant="primary"
          :label="translate('plugins.list.install')"
          @click="installOpen = true"
        >
          {{ translate('plugins.list.install') }}
        </DsButton>
      </div>
    </header>

    <DsAlert
      v-if="controller.lastRefreshFailed.value && controller.rows.value.length > 0"
      level="warning"
      :title="translate('plugins.list.loadFailed')"
      :description="translate('state.partial')"
    />

    <DsErrorState
      v-if="
        controller.lastRefreshFailed.value &&
        controller.rows.value.length === 0 &&
        !controller.loading.value
      "
      :title="translate('plugins.list.loadFailed')"
      :retry-label="translate('ds.common.retry')"
      @retry="controller.refresh()"
    />

    <DsTable
      v-else-if="hasRows"
      :label="translate('plugins.list.title')"
      :columns="COLUMNS"
      :rows="controller.visibleRows.value as unknown as Record<string, unknown>[]"
      row-key="id"
      :loading="controller.loading.value"
      :partial-error="
        controller.lastRefreshFailed.value ? translate('plugins.list.loadFailed') : ''
      "
      sort-key="label"
      sort-direction="asc"
      @row-action="openDetail(rowOf($event))"
    >
      <template #cell-label="{ row }">
        <button class="plugins__name" type="button" @click="openDetail(rowOf(row))">
          <span class="plugins__name-label">{{ rowOf(row).label }}</span>
          <span class="plugins__name-id">{{ rowOf(row).id }}</span>
        </button>
      </template>
      <template #cell-state="{ row }">
        <span class="plugins__state">
          <DsStatusIndicator
            :state="pluginStateView(rowOf(row).state).uiState"
            :object="rowOf(row).label"
            :label="translate(pluginStateView(rowOf(row).state).labelKey)"
          />
        </span>
      </template>
      <template #cell-mode="{ row }">
        <DsBadge :label="rowOf(row).mode" variant="mono" />
      </template>
      <template #cell-description="{ row }">
        <span class="plugins__description">{{ rowOf(row).description || '—' }}</span>
      </template>
      <template #cell-actions="{ row }">
        <span class="plugins__actions">
          <DsTooltip v-if="rowMenuHint(rowOf(row)) !== null" :label="rowMenuHint(rowOf(row)) ?? ''">
            <DsIconButton
              :label="translate('plugins.list.menu.label', { plugin: rowOf(row).label })"
              @click="openMenuFor = rowOf(row).id"
            >
              <component :is="icon('moreActions')" :size="ICON_SIZES.sm" aria-hidden="true" />
            </DsIconButton>
          </DsTooltip>
          <DsIconButton
            v-else
            :label="translate('plugins.list.menu.label', { plugin: rowOf(row).label })"
            @click="openMenuFor = rowOf(row).id"
          >
            <component :is="icon('moreActions')" :size="ICON_SIZES.sm" aria-hidden="true" />
          </DsIconButton>
          <DsActionMenu
            :open="openMenuFor === rowOf(row).id"
            :items="rowItems(rowOf(row))"
            @select="onMenuSelect($event, rowOf(row))"
            @close="openMenuFor = null"
          />
        </span>
      </template>
    </DsTable>

    <DsEmptyState
      v-else-if="controller.rows.value.length > 0"
      :title="translate('plugins.list.filtered.empty.title')"
      :description="translate('plugins.list.filtered.empty.description')"
      icon="filter"
    />

    <DsEmptyState
      v-else-if="!controller.loading.value && !controller.lastRefreshFailed.value"
      :title="translate('plugins.list.empty.title')"
      :description="translate('plugins.list.empty.description')"
      icon="plugins"
      :action-label="translate('plugins.list.empty.action')"
      primary-action
      @action="installOpen = true"
    />

    <InstallPluginDialog
      :open="installOpen"
      v-bind:api="installClient"
      @close="installOpen = false"
      @installed="onInstalled"
    />

    <DsConfirmationDialog
      :open="uninstallTarget !== null"
      :title="translate('plugins.list.uninstall.title')"
      :description="
        uninstallTarget === null
          ? ''
          : translate('plugins.list.uninstall.description', { plugin: uninstallTarget.label })
      "
      :confirm-label="translate('plugins.list.uninstall.confirm')"
      :cancel-label="translate('ds.common.cancel')"
      @confirm="onUninstallConfirmed"
      @cancel="uninstallTarget = null"
    />
  </section>
</template>

<style scoped>
.plugins {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  max-width: var(--orbit-layout-content-max);
  padding: var(--orbit-space-4);
  min-height: 0;
}

.plugins__header {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.plugins__title {
  margin: 0;
  font-size: var(--orbit-font-size-xl);
  font-weight: var(--orbit-font-weight-semibold);
}

.plugins__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--orbit-space-3);
}

.plugins__search {
  flex: 1 1 16rem;
  min-width: 12rem;
}

.plugins__filter {
  width: 12rem;
}

.plugins__name {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  padding: 0;
  border: none;
  background: none;
  cursor: pointer;
  color: inherit;
  font: inherit;
  text-align: left;
}

.plugins__name:focus-visible {
  outline: var(--orbit-border-width-medium) solid var(--orbit-color-focus);
  outline-offset: 2px;
  border-radius: var(--orbit-radius-sm);
}

.plugins__name-id {
  font-family: var(--orbit-font-family-mono);
  font-size: var(--orbit-font-size-xs);
  color: var(--orbit-color-text-muted);
}

.plugins__state {
  white-space: nowrap;
}

.plugins__actions {
  display: inline-flex;
  align-items: center;
  position: relative;
}

.plugins__description {
  color: var(--orbit-color-text-muted);
}
</style>
