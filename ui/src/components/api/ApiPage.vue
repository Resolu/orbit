<script setup lang="ts">
/**
 * /api page (prompt 07-03, ui 09, CUI-901..905).
 *
 * Three tabs (CUI-306): **Routes** (the inventory of 07-01 with a state
 * derived from the provider plugin, CUI-901, and the manifest/registrations
 * banner, CUI-902), **Erreurs récentes** (the API domain of the Core logs,
 * CUI-903) and **Découverte** (OpenAPI links + the principals/keys section,
 * ARCH-004/OQ-05(b)). Read-only on the routes (CUI-905); only the named keys
 * are writable, confirmed and audited Core-side.
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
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
import type { FunctionalState, SegmentedOption, SelectOption, TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useApiGateway } from '@/composables/useApiGateway'
import { createCoreApiEventSource, type ApiGatewayEventSource } from '@/services/api-gateway-events'
import { CoreApiError } from '@/services/core-api'
import { useRouterStore } from '@/stores/router'
import type { ApiKeyCreated, ApiRouteRow } from '@/types/api-gateway'

import ApiDiscoveryTab from './ApiDiscoveryTab.vue'
import ApiErrorsTab from './ApiErrorsTab.vue'
import ApiInconsistencyBanner from './ApiInconsistencyBanner.vue'
import ApiKeysSection from './ApiKeysSection.vue'
import ApiRouteDetailPanel from './ApiRouteDetailPanel.vue'
import ApiRoutePath from './ApiRoutePath.vue'

const props = defineProps<{
  initialRoute?: { pluginId: string; apiName: string; version: string } | null
  /** Injection seam (tests); defaults to the single 04-04 WebSocket. */
  eventSource?: ApiGatewayEventSource | null
}>()

const router = useRouterStore()

function createEventSourceSafely(): ApiGatewayEventSource | null {
  try {
    return createCoreApiEventSource()
  } catch {
    // Live refresh is an enhancement only: GET reconciliation keeps the
    // page correct without it (DEC-T13).
    return null
  }
}

const controller = useApiGateway({
  events: props.eventSource ?? createEventSourceSafely(),
})

// ---- tabs (CUI-306/CUI-314 deep-linkable) ---------------------------------

const activeTab = ref<'routes' | 'errors' | 'discovery'>('routes')

const tabs = computed<SegmentedOption[]>(() => [
  { value: 'routes', label: `${translate('api.tab.routes')} (${controller.rows.value.length})` },
  { value: 'errors', label: `${translate('api.tab.errors')} (${controller.errors.value.length})` },
  { value: 'discovery', label: translate('api.tab.discovery') },
])

watch(
  () => router.route.query['tab'],
  (tab) => {
    if (tab === 'routes' || tab === 'errors' || tab === 'discovery') activeTab.value = tab
  },
  { immediate: true },
)

watch(activeTab, (tab) => {
  if (router.route.query['tab'] !== tab) {
    const suffix = tab === 'routes' ? '' : `?tab=${tab}`
    router.navigate(`/api${suffix}`, { history: 'replace' })
  }
})

// ---- routes table ----------------------------------------------------------

const query = ref('')
const providerFilter = ref('')
const stateFilter = ref('')

const filteredRows = computed(() =>
  controller.rows.value.filter((row) => {
    if (providerFilter.value !== '' && row.pluginId !== providerFilter.value) return false
    if (stateFilter.value !== '' && row.health !== stateFilter.value) return false
    const term = query.value.trim().toLowerCase()
    if (
      term !== '' &&
      !row.fullPath.toLowerCase().includes(term) &&
      !row.pluginName.toLowerCase().includes(term) &&
      !row.summary.toLowerCase().includes(term)
    ) {
      return false
    }
    return true
  }),
)

const providerOptions = computed<SelectOption[]>(() => {
  const ids = [...new Set(controller.rows.value.map((row) => row.pluginId))].sort()
  return [
    { value: '', label: translate('capabilities.filter.all') },
    ...ids.map((id) => ({ value: id, label: pluginLabel(id) })),
  ]
})

const stateOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  { value: 'active', label: translate('api.state.active') },
  { value: 'down', label: translate('api.state.down') },
  { value: 'error', label: translate('api.state.error') },
])

function pluginLabel(pluginId: string): string {
  const row = controller.rows.value.find((entry) => entry.pluginId === pluginId)
  return row ? `${row.pluginName} (${pluginId})` : pluginId
}

const COLUMNS: TableColumn[] = [
  { key: 'method', label: translate('api.column.method'), priority: 'primary' },
  { key: 'fullPath', label: translate('api.column.path'), priority: 'primary', mono: true },
  { key: 'major', label: translate('api.column.version'), priority: 'secondary' },
  { key: 'health', label: translate('api.column.state'), priority: 'primary' },
  { key: 'errors24h', label: translate('api.column.errors'), priority: 'secondary' },
  { key: 'provider', label: translate('api.column.provider'), priority: 'secondary' },
  { key: 'latency', label: translate('api.column.latency'), priority: 'secondary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): ApiRouteRow {
  return row as unknown as ApiRouteRow
}

function stateUi(health: ApiRouteRow['health']): FunctionalState {
  if (health === 'active') return 'running'
  if (health === 'error') return 'failed'
  return 'offline'
}

function detailPath(row: ApiRouteRow): string {
  return `/api/${encodeURIComponent(row.pluginId)}/${encodeURIComponent(row.apiName)}/v${row.major}`
}

function openRow(row: ApiRouteRow): void {
  router.navigate(detailPath(row))
}

// ---- initial deep-linked detail -------------------------------------------

watch(
  [() => props.initialRoute, controller.rows, controller.loading],
  () => {
    const target = props.initialRoute
    if (!target || controller.loading.value) return
    const row = controller.rows.value.find(
      (entry) =>
        entry.pluginId === target.pluginId &&
        entry.apiName === target.apiName &&
        String(entry.major) === target.version,
    )
    if (row && controller.detailRow.value?.key !== row.key) {
      void controller.openDetail(row)
    }
  },
  { immediate: true },
)

function closeDetail(): void {
  controller.closeDetail()
  if (router.route.name === 'api-route') router.navigate('/api', { history: 'replace' })
}

// ---- keys (the only writes of the page) -----------------------------------

const createdKey = ref<ApiKeyCreated | null>(null)
const keyBusy = ref(false)
const keyError = ref<string | null>(null)

async function onCreateKey(name: string): Promise<void> {
  keyBusy.value = true
  keyError.value = null
  try {
    createdKey.value = await controller.createKey(name)
  } catch (error) {
    keyError.value = error instanceof CoreApiError ? error.message : translate('api.keys.error')
  } finally {
    keyBusy.value = false
  }
}

async function onRevokeKey(keyId: string): Promise<void> {
  keyBusy.value = true
  keyError.value = null
  try {
    await controller.revokeKey(keyId)
  } catch (error) {
    keyError.value = error instanceof CoreApiError ? error.message : translate('api.keys.error')
  } finally {
    keyBusy.value = false
  }
}

// ---- lifecycle -------------------------------------------------------------

onMounted(() => {
  controller.start()
})

onUnmounted(() => {
  controller.stop()
})
</script>

<template>
  <section class="api" data-page="api">
    <header class="api__header">
      <div>
        <h1 class="api__title">{{ translate('nav.item.api') }}</h1>
        <p class="api__description">{{ translate('api.description') }}</p>
      </div>
      <div class="api__header-tools">
        <DsTooltip :label="translate('api.gateway.tooltip')">
          <DsStatusIndicator
            :state="controller.loadFailed.value ? 'failed' : controller.loading.value ? 'pending' : 'running'"
            :label="translate('api.gateway.label')"
            object="Gateway"
          />
        </DsTooltip>
        <DsButton variant="secondary" @click="controller.load()">
          {{ translate('api.refresh') }}
        </DsButton>
      </div>
    </header>

    <DsSegmented v-model="activeTab" :options="tabs" :label="translate('nav.item.api')" />

    <div v-if="controller.loading.value" class="api__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="controller.loadFailed.value && controller.rows.value.length === 0"
      :title="translate('api.error.generic')"
      :retry-label="translate('ds.common.retry')"
      @retry="controller.load()"
    />

    <template v-else>
      <!-- ------------------------------------------------------- Routes -->
      <template v-if="activeTab === 'routes'">
        <ApiInconsistencyBanner
          :items="controller.inconsistencies.value"
          @navigate="router.navigate($event)"
        />

        <div class="api__filters">
          <DsSearchInput
            v-model="query"
            :label="translate('api.search.label')"
            :placeholder="translate('api.search.placeholder')"
          />
          <DsSelect
            v-model="providerFilter"
            :label="translate('api.filter.provider')"
            :options="providerOptions"
            size="sm"
          />
          <DsSelect
            v-model="stateFilter"
            :label="translate('api.filter.state')"
            :options="stateOptions"
            size="sm"
          />
        </div>

        <DsEmptyState
          v-if="controller.rows.value.length === 0"
          :title="translate('api.empty.title')"
          :description="translate('api.empty.description')"
          icon="api"
          :action-label="translate('api.empty.action')"
          primary-action
          @action="router.navigate('/plugins')"
        />
        <DsEmptyState
          v-else-if="filteredRows.length === 0"
          :title="translate('api.empty.filteredTitle')"
          :description="translate('api.empty.filteredDescription')"
          icon="search"
        />
        <DsTable
          v-else
          :label="translate('nav.item.api')"
          :columns="COLUMNS"
          :rows="filteredRows as unknown as Record<string, unknown>[]"
          row-key="key"
        >
          <template #cell-method="{ row }">
            <DsBadge :label="rowOf(row).method" variant="mono" :truncate="false" />
          </template>

          <template #cell-fullPath="{ row }">
            <ApiRoutePath :path="rowOf(row).fullPath" />
          </template>

          <template #cell-major="{ row }">
            <span class="api__version">v{{ rowOf(row).major }}</span>
          </template>

          <template #cell-health="{ row }">
            <DsTooltip :label="rowOf(row).stateLabel">
              <DsStatusIndicator
                :state="stateUi(rowOf(row).health)"
                :object="rowOf(row).pluginId"
                :label="rowOf(row).health"
              />
            </DsTooltip>
          </template>

          <template #cell-errors24h="{ row }">
            <DsTooltip
              v-if="rowOf(row).errors24h === null"
              :label="translate('api.partial.noStats')"
            >
              <span class="api__muted">—</span>
            </DsTooltip>
            <span v-else class="api__numeric">{{ rowOf(row).errors24h }}</span>
          </template>

          <template #cell-provider="{ row }">
            <DsRefDisplay
              :value="rowOf(row).pluginName"
              :link="`/plugins/${encodeURIComponent(rowOf(row).pluginId)}`"
              @navigate="router.navigate($event)"
            />
          </template>

          <template #cell-latency>
            <DsTooltip :label="translate('api.partial.noLatency')">
              <span class="api__muted">—</span>
            </DsTooltip>
          </template>

          <template #cell-actions="{ row }">
            <DsButton variant="ghost" size="sm" @click="openRow(rowOf(row))">
              {{ translate('permissions.action.details') }}
            </DsButton>
          </template>
        </DsTable>
      </template>

      <!-- ---------------------------------------------- Erreurs récentes -->
      <ApiErrorsTab
        v-else-if="activeTab === 'errors'"
        v-model:code="controller.errorCodeFilter.value"
        v-model:plugin="controller.errorPluginFilter.value"
        :rows="controller.errors.value"
        :filtered="controller.filteredErrors.value"
        :code-options="controller.errorCodeOptions.value"
        :plugin-options="controller.errorPluginOptions.value"
        @navigate="router.navigate($event)"
      />

      <!-- --------------------------------------------------- Découverte -->
      <template v-else>
        <ApiDiscoveryTab :plugins="controller.inventory.value" />
        <ApiKeysSection
          :keys="controller.keys.value"
          :principals="controller.httpClientPrincipals.value"
          :grants="controller.httpGrants.value"
          :created="createdKey"
          :busy="keyBusy"
          :error="keyError"
          @create="onCreateKey"
          @revoke="onRevokeKey"
          @dismiss-created="createdKey = null"
          @navigate="router.navigate($event)"
        />
      </template>
    </template>

    <ApiRouteDetailPanel
      :open="controller.detailRow.value !== null"
      :row="controller.detailRow.value"
      :contract="controller.detailContract.value"
      :errors="controller.errors.value"
      :loading="controller.detailLoading.value"
      :error="controller.detailError.value"
      @close="closeDetail"
      @navigate="router.navigate($event)"
    />
  </section>
</template>

<style scoped>
.api {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.api__header {
  display: flex;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  align-items: flex-start;
  flex-wrap: wrap;
}

.api__title {
  margin: 0;
  font-size: var(--orbit-type-title-size);
  line-height: var(--orbit-type-title-line-height);
  color: var(--orbit-color-text-primary);
}

.api__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
}

.api__header-tools {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
}

.api__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.api__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}

.api__version,
.api__numeric {
  font-variant-numeric: tabular-nums;
}

.api__muted {
  color: var(--orbit-color-text-muted);
}
</style>
