<script setup lang="ts">
/**
 * /capabilities page (prompt 04-09, ui 07, CUI-701..706).
 *
 * Read-only catalogue (discovery != authorization, ARCH-004/CUI-104). Decisions
 * are delegated to the existing 05-04 permission flow (no local authz logic).
 */
import { computed, onMounted, ref, watch } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { SegmentedOption, SelectOption, TableColumn } from '@/components/ds/types'
import { availabilityUiState } from '@/services/capabilities'
import { translate } from '@/i18n'
import { useCapabilities, CAPABILITY_PAGE_SIZES } from '@/composables/useCapabilities'
import { useRouterStore } from '@/stores/router'
import { formatRelativeTime } from '@/utils/time'
import type { AccessRequest, CapabilityCatalogItem } from '@/types/core-api'

import GrantModal from '@/components/permissions/GrantModal.vue'
import CapabilityDetailPanel from './CapabilityDetailPanel.vue'

const props = defineProps<{ initialRef?: string | null }>()

const router = useRouterStore()
const c = useCapabilities()

const activeTab = ref<'all' | 'authorized' | 'pending'>('all')
const decisionRequest = ref<AccessRequest | null>(null)
const decisionMode = ref<'grant' | 'reject'>('grant')
const decisionOpen = ref(false)
const modalBusy = ref(false)

const tabs = computed<SegmentedOption[]>(() => [
  { value: 'all', label: `${translate('capabilities.tab.all')} (${c.items.value.length})` },
  {
    value: 'authorized',
    label: `${translate('capabilities.tab.authorized')} (${c.items.value.filter((i) => i.access.grants_active > 0).length})`,
  },
  {
    value: 'pending',
    label: `${translate('capabilities.tab.pending')} (${c.pendingCount.value})`,
  },
])

watch(activeTab, (tab) => {
  if (tab === 'authorized') c.filters.value.authorization = 'authorized'
  else if (tab === 'pending') c.filters.value.authorization = 'pending'
  else if (c.filters.value.authorization === 'authorized' || c.filters.value.authorization === 'pending') {
    c.filters.value.authorization = 'all'
  }
  c.pageIndex.value = 0
})

onMounted(() => {
  void c.load().then(() => {
    if (props.initialRef) void c.openDetail(props.initialRef)
  })
})

const kindOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  ...['api', 'tool', 'mcp', 'generic', 'event'].map((kind) => ({ value: kind, label: kind })),
])
const providerOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  ...c.providerOptions.value,
])
const authorizationOptions = computed<SelectOption[]>(() => [
  { value: 'all', label: translate('capabilities.filter.all') },
  { value: 'authorized', label: translate('capabilities.filter.authorized') },
  { value: 'not_authorized', label: translate('capabilities.filter.notAuthorized') },
  { value: 'pending', label: translate('capabilities.filter.pending') },
])

const COLUMNS: TableColumn[] = [
  { key: 'ref', label: translate('capabilities.column.reference'), priority: 'primary', mono: true },
  { key: 'kind', label: translate('capabilities.column.type'), priority: 'secondary' },
  { key: 'provider', label: translate('capabilities.column.provider'), priority: 'primary' },
  { key: 'availability', label: translate('capabilities.column.availability'), priority: 'primary' },
  { key: 'access', label: translate('capabilities.column.access'), priority: 'primary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

const PENDING_COLUMNS: TableColumn[] = [
  { key: 'consumer', label: translate('permissions.column.consumer'), priority: 'primary', mono: true },
  { key: 'capability', label: translate('capabilities.column.reference'), priority: 'primary', mono: true },
  { key: 'reason', label: translate('capabilities.column.reason'), priority: 'secondary' },
  { key: 'date', label: translate('capabilities.column.date'), priority: 'secondary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): CapabilityCatalogItem {
  return row as unknown as CapabilityCatalogItem
}
function reqOf(row: Record<string, unknown>): AccessRequest {
  return row as unknown as AccessRequest
}

const pageSizeModel = computed<string>({
  get: () => String(c.pageSize.value),
  set: (value) => {
    const size = Number(value)
    if (CAPABILITY_PAGE_SIZES.includes(size)) {
      c.pageSize.value = size
      c.pageIndex.value = 0
    }
  },
})

const paginationSummary = computed<string>(() => {
  const total = c.filteredItems.value.length
  if (total === 0) return ''
  const from = c.pageIndex.value * c.pageSize.value + 1
  const to = Math.min(total, from + c.pagedItems.value.length - 1)
  return translate('permissions.pagination.summary', { from, to, total })
})

function openDetail(item: CapabilityCatalogItem): void {
  void c.openDetail(item.ref)
}

function openDecision(request: AccessRequest, mode: 'grant' | 'reject'): void {
  decisionRequest.value = request
  decisionMode.value = mode
  void c.loadCapabilitiesForModal()
  decisionOpen.value = true
}

function openDecisionForRef(
  ref: string,
  requestId?: string | null,
  mode: 'grant' | 'reject' = 'grant',
): void {
  const request =
    c.pendingRequests.value.find((r) => r.request_id === requestId) ??
    c.pendingRequests.value.find((r) => r.capability === ref && r.state === 'pending')
  if (!request) {
    // fallback: go to permissions pending tab where decisions are always available
    router.navigate('/permissions?tab=requests')
    return
  }
  openDecision(request, mode)
}

async function onDecisionSubmit(input: {
  mode: 'create' | 'grant' | 'reject'
  consumer: string
  capability: string
  reason: string
  scope: string
  notify: boolean
  dangerousConfirmed: boolean
}): Promise<void> {
  if (decisionRequest.value === null) return
  modalBusy.value = true
  try {
    const granted = input.mode === 'grant'
    const done = await c.decideRequest(decisionRequest.value, granted, {
      // CUI-604: the traced confirmation travels with the granting branch;
      // the Core refuses a dangerous tool without it.
      dangerousConfirmed: input.dangerousConfirmed,
    })
    if (done) decisionOpen.value = false
  } finally {
    modalBusy.value = false
  }
}

function availabilityLabel(item: CapabilityCatalogItem): string {
  return item.availability.label
}
</script>

<template>
  <section class="capabilities" data-page="capabilities">
    <header class="capabilities__header">
      <div>
        <h1 class="capabilities__title">{{ translate('nav.item.capabilities') }}</h1>
        <p class="capabilities__description">{{ translate('capabilities.description') }}</p>
      </div>
      <div class="capabilities__tools">
        <DsSearchInput
          v-model="c.filters.value.query"
          :label="translate('capabilities.search.label')"
          :placeholder="translate('capabilities.search.placeholder')"
        />
        <DsButton variant="secondary" @click="c.load()">{{ translate('ds.common.retry').replace('Retry', 'Refresh') }}</DsButton>
      </div>
    </header>

    <DsSegmented v-model="activeTab" :options="tabs" :label="translate('nav.item.capabilities')" />

    <div v-if="c.loading.value" class="capabilities__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="c.loadFailed.value"
      :title="translate('capabilities.error.generic')"
      :retry-label="translate('ds.common.retry')"
      @retry="c.load()"
    />

    <template v-else>
      <div class="capabilities__filters">
        <DsSelect v-model="c.filters.value.kind" :label="translate('capabilities.filter.type')" :options="kindOptions" size="sm" />
        <DsSelect v-model="c.filters.value.provider" :label="translate('capabilities.filter.provider')" :options="providerOptions" size="sm" />
        <DsSelect v-model="c.filters.value.authorization" :label="translate('capabilities.filter.authorization')" :options="authorizationOptions" size="sm" />
      </div>

      <template v-if="activeTab !== 'pending'">
        <DsEmptyState
          v-if="c.items.value.length === 0"
          :title="translate('capabilities.empty.title')"
          :description="translate('capabilities.empty.description')"
          icon="capabilities"
          :action-label="translate('nav.item.plugins')"
          primary-action
          @action="router.navigate('/plugins')"
        />
        <DsEmptyState
          v-else-if="c.filteredItems.value.length === 0"
          :title="translate('capabilities.empty.filtered.title')"
          :description="translate('capabilities.empty.filtered.description')"
          icon="search"
          :action-label="translate('capabilities.empty.filtered.action')"
          primary-action
          @action="c.resetFilters()"
        />
        <template v-else>
          <DsTable
            :label="translate('nav.item.capabilities')"
            :columns="COLUMNS"
            :rows="c.pagedItems.value as unknown as Record<string, unknown>[]"
            row-key="ref"
          >
            <template #cell-ref="{ row }">
              <DsRefDisplay :value="rowOf(row).ref" />
            </template>
            <template #cell-kind="{ row }">
              <DsBadge :label="rowOf(row).kind" variant="mono" />
            </template>
            <template #cell-provider="{ row }">
              <DsRefDisplay
                :value="rowOf(row).provider.plugin_name ?? rowOf(row).provider.plugin_id"
                :link="`/plugins/${encodeURIComponent(rowOf(row).provider.plugin_id)}`"
                @navigate="router.navigate($event)"
              />
            </template>
            <template #cell-availability="{ row }">
              <DsTooltip :label="`${availabilityLabel(rowOf(row))}${rowOf(row).availability.updated_at ? ` · ${rowOf(row).availability.updated_at}` : ''}`">
                <DsStatusIndicator
                  :state="availabilityUiState(rowOf(row))"
                  :object="rowOf(row).provider.plugin_id"
                  :label="availabilityLabel(rowOf(row))"
                />
              </DsTooltip>
            </template>
            <template #cell-access="{ row }">
              <DsTooltip
                :label="translate('capabilities.access.tooltip', {
                  grants: rowOf(row).access.grants_active,
                  pending: rowOf(row).access.requests_pending,
                })"
              >
                <span class="capabilities__access">
                  {{ rowOf(row).access.grants_active }} / {{ rowOf(row).access.requests_pending }}
                </span>
              </DsTooltip>
            </template>
            <template #cell-actions="{ row }">
              <DsButton variant="ghost" size="sm" @click="openDetail(rowOf(row))">
                {{ translate('permissions.action.details') }}
              </DsButton>
            </template>
          </DsTable>

          <p class="capabilities__pagination">
            <span>{{ paginationSummary }}</span>
            <DsSelect
              v-model="pageSizeModel"
              :label="translate('permissions.pagination.size')"
              :options="CAPABILITY_PAGE_SIZES.map((size) => ({ value: String(size), label: String(size) }))"
              size="sm"
            />
            <DsIconButton :label="translate('permissions.pagination.previous')" :disabled="c.pageIndex.value === 0" @click="c.setPageIndex(c.pageIndex.value - 1)">‹</DsIconButton>
            <DsIconButton :label="translate('permissions.pagination.next')" :disabled="c.pageIndex.value >= c.pageCount.value - 1" @click="c.setPageIndex(c.pageIndex.value + 1)">›</DsIconButton>
          </p>
        </template>
      </template>

      <template v-else>
        <DsEmptyState
          v-if="c.pendingRequests.value.length === 0"
          :title="translate('capabilities.empty.pending.title')"
          :description="translate('capabilities.empty.pending.description')"
          icon="notifications"
        />
        <DsTable
          v-else
          :label="translate('capabilities.tab.pending')"
          :columns="PENDING_COLUMNS"
          :rows="c.pendingRequests.value as unknown as Record<string, unknown>[]"
          row-key="request_id"
        >
          <template #cell-consumer="{ row }">
            <DsRefDisplay :value="reqOf(row).consumer" />
          </template>
          <template #cell-capability="{ row }">
            <DsRefDisplay :value="reqOf(row).capability" />
          </template>
          <template #cell-reason="{ row }">
            <span>{{ reqOf(row).reason || '—' }}</span>
          </template>
          <template #cell-date="{ row }">
            <DsTooltip :label="reqOf(row).created_at">
              <span>{{ formatRelativeTime(reqOf(row).created_at) }}</span>
            </DsTooltip>
          </template>
          <template #cell-actions="{ row }">
            <div class="capabilities__decision-actions">
              <DsButton variant="primary" size="sm" @click="openDecision(reqOf(row), 'grant')">
                {{ translate('permissions.requests.decide.grant') }}
              </DsButton>
              <DsButton variant="secondary" size="sm" @click="openDecision(reqOf(row), 'reject')">
                {{ translate('permissions.requests.decide.reject') }}
              </DsButton>
            </div>
          </template>
        </DsTable>
      </template>
    </template>

    <CapabilityDetailPanel
      :open="c.detail.value !== null || c.detailLoading.value || c.detailError.value !== null"
      :detail="c.detail.value"
      :loading="c.detailLoading.value"
      :error="c.detailError.value"
      @close="c.closeDetail()"
      @navigate="router.navigate($event)"
      @decide="(ref, requestId, mode) => openDecisionForRef(ref, requestId, mode)"
    />

    <GrantModal
      :open="decisionOpen"
      :capabilities="c.capabilitiesForModal.value"
      :known-consumers="[]"
      :mode="decisionMode"
      :request="decisionRequest"
      :busy="modalBusy"
      @cancel="decisionOpen = false"
      @submit="onDecisionSubmit"
    />
  </section>
</template>

<style scoped>
.capabilities {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.capabilities__header {
  display: flex;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  align-items: flex-start;
  flex-wrap: wrap;
}
.capabilities__title {
  margin: 0;
  font-size: var(--orbit-type-title-size);
  line-height: var(--orbit-type-title-line-height);
  color: var(--orbit-color-text-primary);
}
.capabilities__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
}
.capabilities__tools {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: flex-end;
}
.capabilities__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}
.capabilities__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.capabilities__access {
  font-variant-numeric: tabular-nums;
}
.capabilities__pagination {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  color: var(--orbit-color-text-muted);
  margin: 0;
}

.capabilities__decision-actions {
  display: inline-flex;
  gap: var(--orbit-space-2);
}

</style>
