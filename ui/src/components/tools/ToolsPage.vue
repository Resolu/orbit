<script setup lang="ts">
/**
 * /tools page (prompt 06-03, ui 06, CUI-601..605).
 *
 * Two tabs (CUI-306 — two sub-views → Tabs under the view header):
 * - « Catalogue »: the centralised inventory of the native (`core`,
 *   DEC-P12) and plugin tools with the risk badge (CUI-601 — never the
 *   colour alone), the availability state (CUI-602 — a withdrawn tool
 *   renders withdrawn, then leaves the active catalogue) and the
 *   provider/risk/status filters + search (COMP-SEARCH-001);
 * - « Accès par plugin »: the reverse consumer view (ui 06 §4) — the
 *   activated tools and the manifest `recommends.tools` suggestions
 *   (CUI-506 — a suggestion creates no right) of each plugin, with the
 *   one-screen activation (grant) and the access removal (revoke).
 *
 * Every write (grant/revoke) goes through the Core administration API and
 * is journalised Core-side (CUI-105, PERM-002/007); the CUI-604 reinforced
 * confirmation emits the server-checked `dangerous_confirmed` flag and the
 * Core still refuses without it (CUI-1701). The UI never applies an
 * authorization effect locally.
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { SegmentedOption, SelectOption, TableColumn } from '@/components/ds/types'
import { createCoreToolSource, type ToolEventSource } from '@/services/tools-events'
import { toolAvailabilityUiState, toolDetailPath } from '@/services/tools'
import { translate } from '@/i18n'
import { useRouterStore } from '@/stores/router'
import { useTools } from '@/composables/useTools'
import type { ToolCatalogItem, ToolRecommendation } from '@/types/core-api'

import ToolDetailPanel from './ToolDetailPanel.vue'
import ToolGrantDialog from './ToolGrantDialog.vue'
import ToolRiskBadge from './ToolRiskBadge.vue'

const props = defineProps<{
  initialRef?: string | null
  /** Injection seam (tests); defaults to the single 04-04 WebSocket. */
  eventSource?: ToolEventSource | null
}>()

const router = useRouterStore()

function createCoreToolSourceSafely(): ToolEventSource | null {
  try {
    return createCoreToolSource()
  } catch {
    // The WS source is a live-refresh enhancement only: the page stays
    // fully functional through GET reconciliation without it (DEC-T13).
    return null
  }
}

const controller = useTools({ events: props.eventSource ?? createCoreToolSourceSafely() })

const activeTab = ref<'catalogue' | 'plugins'>('catalogue')

const tabs = computed<SegmentedOption[]>(() => [
  {
    value: 'catalogue',
    label: `${translate('tools.tab.catalogue')} (${controller.items.value.length})`,
  },
  {
    value: 'plugins',
    label: `${translate('tools.tab.plugins')} (${controller.pluginAccess.value.length})`,
  },
])

// CUI-306/CUI-314: the active tab is part of the deep-linkable context —
// restored from the route query, kept in the URL (UX-004). A route
// without the parameter (navigation away) never touches the tab.
watch(
  () => router.route.query['tab'],
  (tab) => {
    if (tab === 'plugins') activeTab.value = 'plugins'
    else if (tab === 'catalogue') activeTab.value = 'catalogue'
  },
  { immediate: true },
)

watch(activeTab, (tab) => {
  if (router.route.query['tab'] !== tab) {
    const suffix = tab === 'plugins' ? '?tab=plugins' : ''
    router.navigate(`/tools${suffix}`, { history: 'replace' })
  }
})

// ---- filters (ui 06 §2) ----------------------------------------------------

const providerOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  ...controller.providerOptions.value,
])

const riskOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  { value: 'safe', label: translate('tools.risk.safe') },
  { value: 'effectful', label: translate('tools.risk.effectful') },
  { value: 'dangerous', label: translate('tools.risk.dangerous') },
])

const statusOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  { value: 'available', label: translate('tools.status.available') },
  { value: 'unavailable', label: translate('tools.status.unavailable') },
  { value: 'withdrawn', label: translate('tools.status.withdrawn') },
])

const COLUMNS: TableColumn[] = [
  { key: 'ref', label: translate('tools.column.name'), priority: 'primary', mono: true },
  { key: 'provider', label: translate('tools.column.provider'), priority: 'primary' },
  { key: 'version', label: translate('tools.column.version'), priority: 'secondary' },
  { key: 'risk', label: translate('tools.column.risk'), priority: 'primary' },
  { key: 'state', label: translate('tools.column.state'), priority: 'primary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): ToolCatalogItem {
  return row as unknown as ToolCatalogItem
}

// EMPTY-007: the explicit partial count — the tools whose tool-specific
// metadata (risk) could not be resolved by the registry.
const resolvedSummary = computed<string | null>(() => {
  const total = controller.items.value.length
  if (total === 0) return null
  const resolved = controller.items.value.filter((item) => item.risk !== null).length
  return resolved === total ? null : translate('tools.partial.resolved', { resolved, total })
})

const nativeToolsAbsent = computed(
  () => !controller.items.value.some((item) => item.provider.is_core),
)

// ---- detail panel + decision dialogs ---------------------------------------

const detailOpen = computed(
  () =>
    controller.detail.value !== null ||
    controller.detailLoading.value ||
    controller.detailError.value !== null,
)

const grantDialog = ref<{
  consumer: string | null
  toolRef: string
  toolName: string
  risk: ToolCatalogItem['risk']
  requestId: string | null
} | null>(null)
const grantBusy = ref(false)

const revokeDialog = ref<{
  consumer: string
  toolRef: string
  toolName: string
  grantId: string | null
} | null>(null)
const revokeBusy = ref(false)

function openDetail(item: ToolCatalogItem): void {
  void controller.openDetail(item.ref)
}

/** CUI-312/CUI-314: the deep-linkable detail route of one tool. */
function goDetailRoute(item: ToolCatalogItem): void {
  router.navigate(toolDetailPath(item))
}

/** Row grant (detail panel, per-plugin view) — CUI-803/CUI-604 flow. */
function onGrantConsumer(consumer: string, toolRef?: string): void {
  const detail = controller.detail.value
  if (detail !== null && (toolRef === undefined || toolRef === detail.ref)) {
    grantDialog.value = {
      consumer: consumer === '' ? null : consumer,
      toolRef: detail.ref,
      toolName: detail.name,
      risk: detail.risk,
      requestId: controller.pendingRequestOf(consumer),
    }
    return
  }
  const toolRefValue = toolRef ?? ''
  const item = controller.items.value.find((entry) => entry.ref === toolRefValue)
  const risk = item?.risk ?? null
  const name = item?.name ?? toolRefValue
  grantDialog.value = {
    consumer: consumer === '' ? null : consumer,
    toolRef: toolRefValue,
    toolName: name,
    risk,
    requestId: null,
  }
}

/** Per-plugin activation of a recommended tool (CUI-506 — one screen). */
function onActivateRecommendation(pluginId: string, suggestion: ToolRecommendation): void {
  grantDialog.value = {
    consumer: `plugin:${pluginId}`,
    toolRef: suggestion.ref,
    toolName: suggestion.name,
    risk: suggestion.risk,
    requestId: null,
  }
}

async function onGrantConfirm(input: { consumer: string; dangerousConfirmed: boolean }): Promise<void> {
  const dialog = grantDialog.value
  if (dialog === null) return
  grantBusy.value = true
  try {
    const done = await controller.grantAccess({
      consumer: input.consumer,
      tool: { ref: dialog.toolRef, risk: dialog.risk, name: dialog.toolName },
      requestId: dialog.requestId,
      dangerousConfirmed: input.dangerousConfirmed,
    })
    // CUI-1703: a Core refusal keeps the dialogue open — the explicit
    // error state invites the retry, nothing is half-applied.
    if (done) grantDialog.value = null
  } finally {
    grantBusy.value = false
  }
}

/** Row revoke — CUI-802: simple confirmation naming consumer + capability
 * (the canonical reference, CUI-107) and announcing the immediate effect. */
function onRevokeConsumer(consumer: string, toolRef: string, grantId: string | null): void {
  revokeDialog.value = {
    consumer,
    toolRef,
    // The canonical reference names the capability unambiguously (CUI-107).
    toolName: toolRef,
    grantId,
  }
}

function onRevokeRecommendation(pluginId: string, toolRef: string, grantId: string | null): void {
  onRevokeConsumer(`plugin:${pluginId}`, toolRef, grantId)
}

async function onRevokeConfirm(): Promise<void> {
  const dialog = revokeDialog.value
  if (dialog === null) return
  revokeBusy.value = true
  try {
    const done = await controller.revokeAccess({
      consumer: dialog.consumer,
      tool: { ref: dialog.toolRef, name: dialog.toolName },
      grantId: dialog.grantId,
    })
    if (done) revokeDialog.value = null
  } finally {
    revokeBusy.value = false
  }
}

const revokeDescription = computed(() => {
  const dialog = revokeDialog.value
  if (dialog === null) return ''
  return translate('tools.revoke.description', {
    consumer: dialog.consumer,
    tool: dialog.toolName,
  })
})

// ---- lifecycle --------------------------------------------------------------

onMounted(() => {
  controller.start()
  if (props.initialRef) {
    const value = props.initialRef.trim()
    if (value !== '') void controller.openDetail(value)
  }
})

onUnmounted(() => {
  controller.stop()
})
</script>

<template>
  <section class="tools" data-page="tools">
    <header class="tools__header">
      <div>
        <h1 class="tools__title">{{ translate('nav.item.tools') }}</h1>
        <p class="tools__description">{{ translate('tools.description') }}</p>
      </div>
      <div class="tools__header-tools">
        <DsSearchInput
          v-model="controller.filters.value.query"
          :label="translate('tools.search.label')"
          :placeholder="translate('tools.search.placeholder')"
        />
        <DsButton variant="secondary" @click="controller.load()">
          {{ translate('tools.refresh') }}
        </DsButton>
      </div>
    </header>

    <DsSegmented v-model="activeTab" :options="tabs" :label="translate('nav.item.tools')" />

    <div v-if="controller.loading.value" class="tools__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="controller.loadFailed.value"
      :title="translate('tools.error.generic')"
      :retry-label="translate('ds.common.retry')"
      @retry="controller.load()"
    />

    <template v-else>
      <DsAlert
        v-if="resolvedSummary !== null"
        level="info"
        :title="resolvedSummary"
      />

      <!-- ---------------------------------------------------- Catalogue --->
      <template v-if="activeTab === 'catalogue'">
        <div class="tools__filters">
          <DsSelect
            v-model="controller.filters.value.provider"
            :label="translate('capabilities.filter.provider')"
            :options="providerOptions"
            size="sm"
          />
          <DsSelect
            v-model="controller.filters.value.risk"
            :label="translate('tools.filter.risk')"
            :options="riskOptions"
            size="sm"
          />
          <DsSelect
            v-model="controller.filters.value.status"
            :label="translate('tools.filter.status')"
            :options="statusOptions"
            size="sm"
          />
        </div>

        <DsEmptyState
          v-if="controller.items.value.length === 0"
          :title="translate('tools.empty.title')"
          :description="translate('tools.empty.description')"
          icon="tools"
          :action-label="translate('tools.empty.action')"
          primary-action
          @action="router.navigate('/settings')"
        />
        <DsEmptyState
          v-else-if="controller.filteredItems.value.length === 0"
          :title="translate('tools.empty.filtered.title')"
          :description="translate('tools.empty.filtered.description')"
          icon="search"
          :action-label="translate('capabilities.empty.filtered.action')"
          primary-action
          @action="controller.resetFilters()"
        />
        <DsTable
          v-else
          :label="translate('nav.item.tools')"
          :columns="COLUMNS"
          :rows="controller.filteredItems.value as unknown as Record<string, unknown>[]"
          row-key="ref"
        >
          <template #cell-ref="{ row }">
            <DsRefDisplay :value="rowOf(row).ref" />
          </template>

          <template #cell-provider="{ row }">
            <span class="tools__provider">
              <DsBadge
                v-if="rowOf(row).provider.is_core"
                :label="translate('tools.provider.core')"
                variant="accent"
              />
              <DsRefDisplay
                v-else
                :value="rowOf(row).provider.plugin_name ?? rowOf(row).provider.plugin_id"
                :link="`/plugins/${encodeURIComponent(rowOf(row).provider.plugin_id)}`"
                @navigate="router.navigate($event)"
              />
            </span>
          </template>

          <template #cell-version="{ row }">
            <span class="tools__version">{{ rowOf(row).version ?? `v${rowOf(row).major}` }}</span>
          </template>

          <template #cell-risk="{ row }">
            <ToolRiskBadge :risk="rowOf(row).risk" />
          </template>

          <template #cell-state="{ row }">
            <DsTooltip
              :label="`${rowOf(row).availability.label}${rowOf(row).availability.reason ? ` — ${rowOf(row).availability.reason}` : ''}`"
            >
              <DsStatusIndicator
                :state="toolAvailabilityUiState(rowOf(row))"
                :object="rowOf(row).name"
                :label="rowOf(row).availability.label"
              />
            </DsTooltip>
          </template>

          <template #cell-actions="{ row }">
            <div class="tools__actions">
              <DsButton variant="ghost" size="sm" @click="openDetail(rowOf(row))">
                {{ translate('permissions.action.details') }}
              </DsButton>
              <DsButton
                variant="ghost"
                size="sm"
                class="tools__open-route"
                :aria-label="translate('tools.openRoute', { name: rowOf(row).name })"
                @click.stop="goDetailRoute(rowOf(row))"
              >
                ↗
              </DsButton>
            </div>
          </template>
        </DsTable>

        <p v-if="nativeToolsAbsent" class="tools__hint">
          {{ translate('tools.empty.nativeHint') }}
        </p>
      </template>

      <!-- -------------------------------------------- Accès par plugin --->
      <template v-else>
        <DsEmptyState
          v-if="controller.pluginAccess.value.length === 0"
          :title="translate('tools.plugins.empty.title')"
          :description="translate('tools.plugins.empty.description')"
          icon="plugins"
        />
        <section
          v-for="group in controller.pluginAccess.value"
          :key="group.pluginId"
          class="tools__plugin"
          :data-plugin="group.pluginId"
        >
          <header class="tools__plugin-header">
            <DsRefDisplay
              :value="group.pluginName"
              :link="`/plugins/${encodeURIComponent(group.pluginId)}`"
              @navigate="router.navigate($event)"
            />
            <DsBadge :label="group.state" variant="mono" />
            <span class="tools__plugin-count">
              {{ translate('tools.plugins.activeCount', { count: group.activeTools.length }) }}
            </span>
          </header>

          <DsEmptyState
            v-if="group.activeTools.length === 0 && group.recommendedTools.length === 0"
            :title="translate('tools.plugins.noTools.title')"
            icon="tools"
          />

          <ul v-if="group.activeTools.length > 0" class="tools__tool-list">
            <li v-for="grant in group.activeTools" :key="grant.grant_id" class="tools__tool-row">
              <DsRefDisplay :value="grant.capability" />
              <DsBadge
                v-if="grant.state === 'active'"
                :label="translate('tools.access.state.granted')"
                variant="status"
                state="running"
              />
              <DsButton
                variant="secondary"
                size="sm"
                @click="onRevokeRecommendation(group.pluginId, grant.capability, grant.grant_id)"
              >
                {{ translate('tools.plugins.remove') }}
              </DsButton>
            </li>
          </ul>

          <div v-if="group.recommendedTools.length > 0" class="tools__recommendations">
            <h3 class="tools__recommendations-title">
              {{ translate('tools.plugins.recommended') }}
            </h3>
            <ul class="tools__tool-list">
              <li
                v-for="suggestion in group.recommendedTools"
                :key="suggestion.ref"
                class="tools__tool-row"
                :data-recommended="suggestion.ref"
              >
                <DsRefDisplay :value="suggestion.ref" />
                <ToolRiskBadge :risk="suggestion.risk" />
                <span v-if="!suggestion.registered" class="tools__hint">
                  {{ translate('tools.plugins.notRegistered') }}
                </span>
                <DsButton
                  variant="primary"
                  size="sm"
                  :disabled="!suggestion.registered"
                  @click="onActivateRecommendation(group.pluginId, suggestion)"
                >
                  {{ translate('tools.plugins.activate') }}
                </DsButton>
              </li>
            </ul>
          </div>
        </section>
      </template>
    </template>

    <ToolDetailPanel
      :open="detailOpen"
      :detail="controller.detail.value"
      :loading="controller.detailLoading.value"
      :error="controller.detailError.value"
      @close="controller.closeDetail()"
      @navigate="router.navigate($event)"
      @grant="(consumer) => onGrantConsumer(consumer)"
      @revoke="(consumer, grantId) => onRevokeConsumer(consumer, controller.detail.value?.ref ?? '', grantId)"
    />

    <ToolGrantDialog
      :open="grantDialog !== null"
      :tool-ref="grantDialog?.toolRef ?? ''"
      :tool-name="grantDialog?.toolName ?? ''"
      :risk="grantDialog?.risk ?? null"
      :consumer="grantDialog?.consumer ?? null"
      :known-consumers="controller.knownConsumers()"
      :busy="grantBusy"
      @cancel="grantDialog = null"
      @confirm="onGrantConfirm"
    />

    <DsConfirmationDialog
      :open="revokeDialog !== null"
      :title="translate('tools.revoke.title')"
      :description="revokeDescription"
      :confirm-label="translate('tools.revoke.confirm')"
      danger
      @cancel="revokeDialog = null"
      @confirm="onRevokeConfirm"
    />
  </section>
</template>

<style scoped>
.tools {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.tools__header {
  display: flex;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  align-items: flex-start;
  flex-wrap: wrap;
}

.tools__title {
  margin: 0;
  font-size: var(--orbit-type-title-size);
  line-height: var(--orbit-type-title-line-height);
  color: var(--orbit-color-text-primary);
}

.tools__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
}

.tools__header-tools {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: flex-end;
}

.tools__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.tools__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}

.tools__provider {
  display: inline-flex;
  align-items: center;
}

.tools__version {
  font-variant-numeric: tabular-nums;
  color: var(--orbit-color-text-muted);
}

.tools__actions {
  display: inline-flex;
  gap: var(--orbit-space-2);
}

.tools__hint {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.tools__plugin {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-4);
  background: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-lg);
}

.tools__plugin-header {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  flex-wrap: wrap;
}

.tools__plugin-count {
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.tools__tool-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.tools__tool-row {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  flex-wrap: wrap;
}

.tools__recommendations {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding-top: var(--orbit-space-2);
  border-top: 1px solid var(--orbit-color-border-subtle);
}

.tools__recommendations-title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}
</style>
