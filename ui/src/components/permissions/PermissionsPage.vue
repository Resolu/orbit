<script setup lang="ts">
/**
 * `/permissions` page (prompt 05-04, ui 08 §2..§6, CUI-801..806).
 *
 * Three tabs under the view header (CUI-306: ≥ 3 sub-views → tabs, active
 * tab restored from the route query): **Grants** — every grant in every
 * state (CUI-801: suspended rendered offline with its explanation, revoked
 * rendered cancelled with the revocation timestamp, never removed), the
 * state/interface/consumer/provider filters, the search (COMP-SEARCH-001)
 * and pagination; **Pending requests** — the access-request decisions
 * (CUI-804, both branches journalised, plugin notified); **Audit history**
 * — the read-only authorization-domain projection of the AuditLog
 * (CUI-805/PERM-007, DATA-001 virtualised table).
 *
 * Page states (ui 08 §6): loading skeletons, empty (« No permissions
 * granted » + the default-deny model + the grant action), error + retry,
 * success = toast + inline row update (never a success modal, STATE-004).
 * Writes go through the Core admin API only (CUI-806/CUI-1701); plugin
 * content is plain text (CUI-1705).
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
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
import { grantStateView } from '@/services/permissions'
import { translate } from '@/i18n'
import { usePermissions, GRANT_PAGE_SIZES } from '@/composables/usePermissions'
import { useRouterStore } from '@/stores/router'
import { formatRelativeTime } from '@/utils/time'
import type { AccessRequest, Grant } from '@/types/core-api'

import GrantDetailPanel from './GrantDetailPanel.vue'
import GrantModal from './GrantModal.vue'

const router = useRouterStore()

const controller = usePermissions()
const {
  loading,
  loadFailed,
  grants,
  requests,
  audit,
  capabilities,
  auditLoading,
  auditLoadFailed,
  pendingCount,
} = controller

const activeTab = ref<'grants' | 'requests' | 'audit'>('grants')
const detailGrantId = ref<string | null>(null)
const grantModalOpen = ref(false)
const decisionRequest = ref<AccessRequest | null>(null)
/** Which decision branch the open modal serves (CUI-804). */
const decisionMode = ref<'grant' | 'reject'>('grant')
const modalBusy = ref(false)
const revokeBusy = ref(false)

const tabs = computed<SegmentedOption[]>(() => [
  { value: 'grants', label: `${translate('permissions.tab.grants')} (${grants.value.length})` },
  {
    value: 'requests',
    label: `${translate('permissions.tab.requests')} (${pendingCount.value})`,
  },
  { value: 'audit', label: translate('permissions.tab.audit') },
])

// CUI-314: the active tab is part of the deep-linkable context.
watch(
  () => router.route.query['tab'],
  (tab) => {
    if (tab === 'requests' || tab === 'audit') activeTab.value = tab
  },
  { immediate: true },
)
watch(activeTab, (tab) => {
  if (router.route.query['tab'] !== tab) {
    router.navigate(`/permissions?tab=${tab}`, { history: 'replace' })
  }
  if (tab === 'audit') void controller.loadAudit()
})

onMounted(() => {
  controller.start()
  if (activeTab.value === 'audit') void controller.loadAudit()
})
onUnmounted(() => controller.stop())

// ------------------------------------------------------------- states ---
const hasGrants = computed(() => grants.value.length > 0)
const detailGrant = computed<Grant | null>(
  () => grants.value.find((grant) => grant.grant_id === detailGrantId.value) ?? null,
)

const stateOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('permissions.filter.all') },
  { value: 'active', label: translate('permissions.state.active') },
  { value: 'suspended', label: translate('permissions.state.suspended') },
  { value: 'revoked', label: translate('permissions.state.revoked') },
])
const kindOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('permissions.filter.all') },
  { value: 'tool', label: 'tool' },
  { value: 'api', label: 'api' },
  { value: 'mcp', label: 'mcp' },
  { value: 'generic', label: 'generic' },
  { value: 'event', label: 'event' },
])
const consumerOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('permissions.filter.all') },
  ...controller.knownConsumers.value.map((principal) => ({ value: principal, label: principal })),
])
const providerOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('permissions.filter.all') },
  ...controller.knownProviders.value.map((principal) => ({ value: principal, label: principal })),
])

const GRANT_COLUMNS: TableColumn[] = [
  { key: 'consumer', label: translate('permissions.column.consumer'), priority: 'primary' },
  { key: 'capability', label: translate('permissions.column.capability'), priority: 'primary', mono: true },
  { key: 'kind', label: translate('permissions.column.kind'), priority: 'secondary' },
  { key: 'state', label: translate('permissions.column.state'), priority: 'primary' },
  { key: 'provider', label: translate('permissions.column.provider'), priority: 'secondary' },
  { key: 'scope', label: translate('permissions.column.scope'), priority: 'secondary' },
  { key: 'granted_at', label: translate('permissions.column.grantedAt'), priority: 'secondary' },
  { key: 'granted_by', label: translate('permissions.column.grantedBy'), priority: 'secondary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

const AUDIT_COLUMNS: TableColumn[] = [
  { key: 'ts', label: translate('permissions.column.timestamp'), priority: 'primary', mono: true },
  { key: 'principal', label: translate('permissions.column.principal'), priority: 'primary', mono: true },
  { key: 'object', label: translate('permissions.column.object'), priority: 'primary', mono: true },
  { key: 'action', label: translate('permissions.column.decision'), priority: 'primary', mono: true },
  { key: 'invocation_id', label: translate('permissions.column.context'), priority: 'secondary', mono: true },
  { key: 'result', label: translate('permissions.column.result'), priority: 'primary' },
]

function openDetail(grant: Grant): void {
  detailGrantId.value = grant.grant_id
}

function openGrantModal(): void {
  decisionRequest.value = null
  void controller.loadCapabilities()
  grantModalOpen.value = true
}

/** CUI-804: both decision branches go through the modal (notice, reason,
 * journalisation, plugin notification). */
function openDecisionModal(request: AccessRequest, mode: 'grant' | 'reject'): void {
  decisionRequest.value = request
  decisionMode.value = mode
  void controller.loadCapabilities()
  grantModalOpen.value = true
}

async function onModalSubmit(input: {
  mode: 'create' | 'grant' | 'reject'
  consumer: string
  capability: string
  reason: string
  scope: string
  notify: boolean
  dangerousConfirmed: boolean
}): Promise<void> {
  modalBusy.value = true
  try {
    if (input.mode !== 'create' && decisionRequest.value !== null) {
      // CUI-804: the decision uses the dedicated request endpoints — both
      // branches are journalised Core-side and the plugin is notified. The
      // CUI-604 confirmation flag travels with the granting branch and is
      // re-checked server-side.
      const done = await controller.decideRequest(decisionRequest.value, input.mode === 'grant', {
        dangerousConfirmed: input.dangerousConfirmed,
      })
      if (done) grantModalOpen.value = false
      return
    }
    const scope = input.scope === '' ? undefined : parseScope(input.scope)
    const payload: {
      consumer: string
      capability: string
      reason?: string
      scope?: Record<string, unknown>
      dangerous_confirmed?: boolean
    } = {
      consumer: input.consumer,
      capability: input.capability,
      reason: input.reason,
    }
    if (scope !== undefined) payload.scope = scope
    if (input.dangerousConfirmed) payload.dangerous_confirmed = true
    const done = await controller.createGrant(payload)
    if (done) grantModalOpen.value = false
  } finally {
    modalBusy.value = false
  }
}

function parseScope(raw: string): Record<string, unknown> {
  try {
    const parsed: unknown = JSON.parse(raw)
    if (parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>
    }
  } catch {
    // Free-form scope: kept as a single documented entry.
  }
  return { scope: raw }
}

async function onRevoke(grant: Grant): Promise<void> {
  revokeBusy.value = true
  try {
    await controller.revokeGrant(grant)
  } finally {
    revokeBusy.value = false
  }
}

function rowOf(row: Record<string, unknown>): Grant {
  return row as unknown as Grant
}

const paginationSummary = computed<string>(() => {
  const total = controller.filteredGrants.value.length
  if (total === 0) return ''
  const from = controller.pageIndex.value * controller.pageSize.value + 1
  const to = Math.min(total, from + controller.pagedGrants.value.length - 1)
  return translate('permissions.pagination.summary', { from, to, total })
})

/** DsSelect is string-based; keep the controller's numeric page size. */
const pageSizeModel = computed<string>({
  get: () => String(controller.pageSize.value),
  set: (value) => {
    const size = Number(value)
    if (GRANT_PAGE_SIZES.includes(size)) controller.pageSize.value = size
  },
})

function goPlugins(): void {
  router.navigate('/plugins')
}
</script>

<template>
  <section class="permissions" data-page="permissions">
    <header class="permissions__header">
      <div class="permissions__heading">
        <h1 class="permissions__title">{{ translate('nav.item.permissions') }}</h1>
        <p class="permissions__description">{{ translate('permissions.description') }}</p>
      </div>
      <div class="permissions__tools">
        <DsSearchInput
          v-model="controller.searchQuery.value"
          :label="translate('permissions.search.label')"
          :placeholder="translate('permissions.search.placeholder')"
        />
        <DsButton variant="primary" @click="openGrantModal">
          {{ translate('permissions.action.grant') }}
        </DsButton>
      </div>
    </header>

    <DsSegmented
      v-model="activeTab"
      :options="tabs"
      :label="translate('nav.item.permissions')"
      class="permissions__tabs"
    />

    <!-- Loading (ui 08 §6): skeletons, never a spinner-only page. -->
    <div v-if="loading" class="permissions__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="loadFailed"
      :title="translate('permissions.error.generic')"
      :retry-label="translate('ds.common.retry')"
      @retry="controller.load()"
    />

    <template v-else>
      <!-- ---------------------------------------------------- grants --- -->
      <div v-if="activeTab === 'grants'" class="permissions__tab">
        <div class="permissions__filters">
          <DsSelect
            v-model="controller.stateFilter.value"
            :label="translate('permissions.filter.state')"
            :options="stateOptions"
            size="sm"
          />
          <DsSelect
            v-model="controller.kindFilter.value"
            :label="translate('permissions.filter.kind')"
            :options="kindOptions"
            size="sm"
          />
          <DsSelect
            v-model="controller.consumerDropdownFilter.value"
            :label="translate('permissions.filter.consumer')"
            :options="consumerOptions"
            size="sm"
          />
          <DsSelect
            v-model="controller.providerFilter.value"
            :label="translate('permissions.filter.provider')"
            :options="providerOptions"
            size="sm"
          />
        </div>

        <DsEmptyState
          v-if="!hasGrants"
          :title="translate('permissions.empty.title')"
          :description="translate('permissions.empty.description')"
          icon="permissions"
          :action-label="translate('permissions.action.grant')"
          primary-action
          @action="openGrantModal"
        />

        <template v-else>
          <DsTable
            :label="translate('permissions.tab.grants')"
            :columns="GRANT_COLUMNS"
            :rows="controller.pagedGrants.value as unknown as Record<string, unknown>[]"
            row-key="grant_id"
            :loading="loading"
          >
            <template #cell-consumer="{ row }">
              <DsRefDisplay :value="rowOf(row).consumer" />
            </template>
            <template #cell-capability="{ row }">
              <DsRefDisplay :value="rowOf(row).capability" />
            </template>
            <template #cell-kind="{ row }">
              <DsBadge :label="rowOf(row).capability.split(':')[0] ?? ''" variant="mono" />
            </template>
            <template #cell-state="{ row }">
              <span class="permissions__state">
                <DsStatusIndicator
                  :state="grantStateView(rowOf(row)).uiState"
                  :object="rowOf(row).consumer"
                  :label="translate(grantStateView(rowOf(row)).labelKey as Parameters<typeof translate>[0])"
                />
              </span>
            </template>
            <template #cell-provider="{ row }">
              <DsRefDisplay :value="rowOf(row).provider" />
            </template>
            <template #cell-scope="{ row }">
              <span class="permissions__scope">
                {{
                  Object.keys(rowOf(row).scope).length === 0
                    ? translate('permissions.scope.none')
                    : JSON.stringify(rowOf(row).scope)
                }}
              </span>
            </template>
            <template #cell-granted_at="{ row }">
              <DsTooltip :label="rowOf(row).granted_at">
                <span class="permissions__time">{{ formatRelativeTime(rowOf(row).granted_at) }}</span>
              </DsTooltip>
            </template>
            <template #cell-granted_by="{ row }">
              <span class="permissions__mono">{{ rowOf(row).granted_by }}</span>
            </template>
            <template #cell-actions="{ row }">
              <DsButton
                class="permissions__details"
                variant="ghost"
                size="sm"
                @click="openDetail(rowOf(row))"
              >
                {{ translate('permissions.action.details') }}
              </DsButton>
            </template>
          </DsTable>

          <!-- CUI-801 renderings for suspended/revoked rows. -->
          <p v-if="controller.filteredGrants.value.length > 0" class="permissions__pagination">
            <span>{{ paginationSummary }}</span>
            <DsSelect
              v-model="pageSizeModel"
              :label="translate('permissions.pagination.size')"
              :options="GRANT_PAGE_SIZES.map((size) => ({ value: String(size), label: String(size) }))"
              size="sm"
            />
            <DsIconButton
              :label="translate('permissions.pagination.previous')"
              :disabled="controller.pageIndex.value === 0"
              @click="controller.setPageIndex(controller.pageIndex.value - 1)"
            >
              ‹
            </DsIconButton>
            <DsIconButton
              :label="translate('permissions.pagination.next')"
              :disabled="controller.pageIndex.value >= controller.pageCount.value - 1"
              @click="controller.setPageIndex(controller.pageIndex.value + 1)"
            >
              ›
            </DsIconButton>
          </p>
        </template>
      </div>

      <!-- ------------------------------------------------- requests --- -->
      <div v-else-if="activeTab === 'requests'" class="permissions__tab">
        <DsEmptyState
          v-if="requests.length === 0"
          :title="translate('permissions.requests.empty.title')"
          :description="translate('permissions.requests.empty.description')"
          icon="notifications"
        />
        <ul v-else class="permissions__requests">
          <li
            v-for="request in requests"
            :key="request.request_id"
            class="permissions__request"
            :data-request-state="request.state"
          >
            <div class="permissions__request-main">
              <DsRefDisplay :value="request.consumer" />
              <DsRefDisplay :value="request.capability" />
              <DsBadge
                :label="translate(`permissions.requests.state.${request.state}` as Parameters<typeof translate>[0])"
                :variant="request.state === 'pending' ? 'status' : 'neutral'"
                :state="request.state === 'pending' ? 'pending' : request.state === 'granted' ? 'completed' : 'cancelled'"
              />
            </div>
            <p class="permissions__request-reason">
              {{ translate('permissions.requests.reason') }} :
              {{ request.reason === '' ? '—' : request.reason }}
              <span class="permissions__request-date">
                {{ translate('permissions.requests.requestedAt', { timestamp: formatRelativeTime(request.created_at) }) }}
              </span>
            </p>
            <div v-if="request.state === 'pending'" class="permissions__request-actions">
              <DsButton variant="primary" @click="openDecisionModal(request, 'grant')">
                {{ translate('permissions.requests.decide.grant') }}
              </DsButton>
              <DsButton variant="danger" @click="openDecisionModal(request, 'reject')">
                {{ translate('permissions.requests.decide.reject') }}
              </DsButton>
            </div>
            <p v-else class="permissions__request-decided">
              {{ request.decided_by }} · {{ formatRelativeTime(request.decided_at ?? request.updated_at) }}
            </p>
          </li>
        </ul>
      </div>

      <!-- ---------------------------------------------------- audit --- -->
      <div v-else class="permissions__tab">
        <DsAlert level="info" :title="translate('permissions.audit.readOnly')" />
        <DsEmptyState
          v-if="audit.length === 0 && !auditLoading"
          :title="translate('permissions.audit.empty.title')"
          :description="translate('permissions.audit.empty.description')"
          icon="logs"
        />
        <DsErrorState
          v-else-if="auditLoadFailed"
          :title="translate('permissions.error.generic')"
          :retry-label="translate('ds.common.retry')"
          @retry="controller.loadAudit()"
        />
        <DsTable
          v-else
          :label="translate('permissions.tab.audit')"
          :columns="AUDIT_COLUMNS"
          :rows="audit as unknown as Record<string, unknown>[]"
          row-key="entry_id"
          :loading="auditLoading"
          virtualize
        >
          <template #cell-ts="{ row }">
            <DsTooltip :label="String(row['ts'])">
              <span class="permissions__time">{{ formatRelativeTime(String(row['ts'])) }}</span>
            </DsTooltip>
          </template>
          <template #cell-action="{ row }">
            <span class="permissions__mono">{{ String(row['action']) }}</span>
          </template>
          <!-- CUI-805: read-only — no edit, no delete, no row action at all. -->
        </DsTable>
      </div>
    </template>

    <GrantDetailPanel
      :open="detailGrant !== null"
      :grant="detailGrant"
      :audit-entries="audit"
      :busy="revokeBusy"
      @close="detailGrantId = null"
      @navigate="router.navigate($event)"
      @revoke="onRevoke"
    />

    <GrantModal
      :open="grantModalOpen"
      :capabilities="capabilities"
      :known-consumers="controller.knownConsumers.value"
      :mode="decisionRequest === null ? 'create' : decisionMode"
      :request="decisionRequest"
      :busy="modalBusy"
      @cancel="grantModalOpen = false"
      @submit="onModalSubmit"
    />

    <!-- CUI-106: the cross-link back to the plugin ecosystem keeps context. -->
    <div class="permissions__cross-links">
      <DsButton variant="tertiary" @click="goPlugins">
        {{ translate('nav.item.plugins') }}
      </DsButton>
    </div>
  </section>
</template>

<style scoped>
.permissions {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-4);
}

.permissions__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--orbit-space-4);
}

.permissions__title {
  margin: 0;
  font-size: var(--orbit-type-title-lg-size);
  font-weight: var(--orbit-type-title-weight);
  line-height: var(--orbit-type-title-lg-line-height);
  color: var(--orbit-color-text-primary);
}

.permissions__description {
  margin: var(--orbit-space-1) 0 0;
  font-size: var(--orbit-type-body-md-size);
  color: var(--orbit-color-text-muted);
}

.permissions__tools {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.permissions__tabs {
  align-self: flex-start;
}

.permissions__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.permissions__filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
}

.permissions__state,
.permissions__scope,
.permissions__time,
.permissions__mono {
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.permissions__mono,
.permissions__scope {
  font-family: var(--orbit-type-mono-family);
}

.permissions__pagination {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-muted);
}

.permissions__requests {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.permissions__request {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3);
  background: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
}

.permissions__request-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--orbit-space-2);
}

.permissions__request-reason {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.permissions__request-date {
  color: var(--orbit-color-text-muted);
}

.permissions__request-actions {
  display: flex;
  gap: var(--orbit-space-2);
}

.permissions__request-decided {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-muted);
}

.permissions__cross-links {
  display: flex;
  justify-content: flex-end;
}
</style>
