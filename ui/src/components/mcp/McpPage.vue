<script setup lang="ts">
/**
 * /mcp page (prompt 08-03, ui 10, CUI-1001..1006).
 *
 * Four tabs: **Exposition** (Orbit as an MCP server), **External servers**
 * (third-party MCP servers consumed by plugins), **Clients**
 * (`mcp-client:*`) and **Errors** (the arch. 13 §7 mapping). The two roles
 * are never merged (CUI-1001). Session states follow CONN-001..003 and a
 * lost link marks the data stale without ever clearing it (CUI-1002). Every
 * write goes through a confirmation dialog and is audited Core-side
 * (CUI-1004/1006).
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { SegmentedOption, SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useMcpGateway, type McpGatewayApi } from '@/composables/useMcpGateway'
import { createCoreMcpEventSource, type McpEventSource } from '@/services/mcp-events'
import { serverMatches } from '@/services/mcp'
import { useRouterStore } from '@/stores/router'
import type { McpClient, McpServer } from '@/types/mcp'

import McpClientsTab from './McpClientsTab.vue'
import McpErrorsTab from './McpErrorsTab.vue'
import McpExposureDetailPanel from './McpExposureDetailPanel.vue'
import McpExposureTab from './McpExposureTab.vue'
import McpServerDetailPanel from './McpServerDetailPanel.vue'
import McpServersTab from './McpServersTab.vue'

const props = defineProps<{
  /** Injection seam (tests); defaults to the single 04-04 WebSocket. */
  eventSource?: McpEventSource | null
  api?: McpGatewayApi
}>()

const router = useRouterStore()

function createEventSourceSafely(): McpEventSource | null {
  try {
    return createCoreMcpEventSource()
  } catch {
    // Live refresh is an enhancement only: GET reconciliation keeps the
    // page correct without it (DEC-T13).
    return null
  }
}

const controller = useMcpGateway({
  events: props.eventSource === undefined ? createEventSourceSafely() : props.eventSource,
  ...(props.api !== undefined ? { api: props.api } : {}),
})

// ---- tabs ------------------------------------------------------------------

type Tab = 'exposure' | 'servers' | 'clients' | 'errors'
const activeTab = ref<Tab>('exposure')

const tabs = computed<SegmentedOption[]>(() => [
  { value: 'exposure', label: `${translate('mcp.tab.exposure')} (${controller.exposure.value.length})` },
  { value: 'servers', label: `${translate('mcp.tab.servers')} (${controller.servers.value.length})` },
  { value: 'clients', label: `${translate('mcp.tab.clients')} (${controller.clients.value.length})` },
  { value: 'errors', label: `${translate('mcp.tab.errors')} (${controller.errors.value.length})` },
])

// ---- filters ---------------------------------------------------------------

const query = ref('')
const serverStateFilter = ref('')

const stateOptions = computed<SelectOption[]>(() => [
  { value: '', label: translate('capabilities.filter.all') },
  { value: 'connected', label: translate('ds.connection.connected') },
  { value: 'disconnected', label: translate('ds.connection.disconnected') },
  { value: 'reconnecting', label: translate('ds.connection.reconnecting') },
])

const filteredExposure = computed(() => {
  const term = query.value.trim().toLowerCase()
  if (term === '') return controller.exposure.value
  return controller.exposure.value.filter(
    (row) =>
      row.plugin_id.toLowerCase().includes(term) ||
      (row.provider.plugin_name ?? '').toLowerCase().includes(term),
  )
})

const filteredServers = computed(() =>
  controller.servers.value.filter(
    (row) =>
      (serverStateFilter.value === '' || row.state === serverStateFilter.value) &&
      serverMatches(row, query.value),
  ),
)

const filteredClients = computed(() => {
  const term = query.value.trim().toLowerCase()
  if (term === '') return controller.clients.value
  return controller.clients.value.filter(
    (row) => row.principal.toLowerCase().includes(term) || row.state.includes(term),
  )
})

const filteredErrors = computed(() => {
  const term = query.value.trim().toLowerCase()
  if (term === '') return controller.errors.value
  return controller.errors.value.filter((row) =>
    [row.orbit_code, row.mcp_error ?? '', row.plugin_id ?? '', row.server ?? '', row.message]
      .join(' ')
      .toLowerCase()
      .includes(term),
  )
})

/** EMPTY-007: sessions still running but whose tool list could not be read. */
const pendingSessions = computed(
  () => controller.servers.value.filter((row) => row.tools === null).length,
)

// ---- details ---------------------------------------------------------------

const selectedServer = ref<McpServer | null>(null)

function openExposure(row: { plugin_id: string }): void {
  void controller.openExposure(row.plugin_id)
}

function openServer(row: McpServer): void {
  selectedServer.value = row
}

function closeServersDetail(): void {
  selectedServer.value = null
}

// ---- confirmed writes (CUI-1004/1006) ---------------------------------------

type Pending =
  | { kind: 'stop'; server: McpServer }
  | { kind: 'reconnect'; server: McpServer }
  | { kind: 'revoke'; client: McpClient }

const pending = ref<Pending | null>(null)

const dialogTitle = computed(() => {
  if (pending.value === null) return ''
  if (pending.value.kind === 'stop') return translate('mcp.confirm.stop.title')
  if (pending.value.kind === 'reconnect') return translate('mcp.confirm.reconnect.title')
  return translate('mcp.confirm.revoke.title')
})

const dialogDescription = computed(() => {
  if (pending.value === null) return ''
  if (pending.value.kind === 'stop') {
    return translate('mcp.confirm.stop.description', { plugin: pending.value.server.plugin_id })
  }
  if (pending.value.kind === 'reconnect') {
    return translate('mcp.confirm.reconnect.description', { server: pending.value.server.server })
  }
  return translate('mcp.confirm.revoke.description', { client: pending.value.client.principal })
})

const dialogConfirm = computed(() => {
  if (pending.value === null) return ''
  if (pending.value.kind === 'stop') return translate('mcp.servers.stop')
  if (pending.value.kind === 'reconnect') return translate('mcp.servers.reconnect')
  return translate('mcp.client.revoke')
})

function askStop(server: McpServer): void {
  pending.value = { kind: 'stop', server }
}

function askReconnect(server: McpServer): void {
  pending.value = { kind: 'reconnect', server }
}

function askRevoke(client: McpClient): void {
  pending.value = { kind: 'revoke', client }
}

async function confirmPending(): Promise<void> {
  const action = pending.value
  pending.value = null
  if (action === null) return
  if (action.kind === 'stop') {
    await controller.stopSession(action.server.plugin_id, action.server.session_id)
    if (selectedServer.value?.session_id === action.server.session_id) {
      selectedServer.value = { ...action.server, state: 'disconnected', pid: null }
    }
  } else if (action.kind === 'reconnect') {
    await controller.reconnectSession(action.server.plugin_id, action.server.session_id)
  } else {
    await controller.revokeClient(action.client.name)
  }
}

// ---- lifecycle -------------------------------------------------------------

onMounted(() => controller.start())
onUnmounted(() => controller.stop())
</script>

<template>
  <section class="mcp" data-page="mcp">
    <header class="mcp__header">
      <div>
        <h1 class="mcp__title">{{ translate('nav.item.mcp') }}</h1>
        <p class="mcp__description">{{ translate('mcp.description') }}</p>
      </div>
      <div class="mcp__header-tools">
        <span class="mcp__gateway-name">orbit-mcp:</span>
        <DsStatusIndicator
          v-if="controller.loadFailed.value"
          state="failed"
          object="orbit-mcp"
          :label="translate('mcp.gateway.failed')"
        />
        <DsConnectionStatus v-else :status="controller.gatewayConnection.value" />
        <DsButton variant="secondary" @click="controller.load()">
          {{ translate('mcp.refresh') }}
        </DsButton>
      </div>
    </header>

    <DsAlert
      v-if="controller.stale.value"
      level="info"
      :title="translate('mcp.stale.title')"
      :description="translate('mcp.stale.description')"
    />

    <DsAlert
      v-if="controller.actionError.value"
      level="error"
      :title="translate('mcp.action.failed')"
      :description="controller.actionError.value"
    />

    <DsSegmented v-model="activeTab" :options="tabs" :label="translate('nav.item.mcp')" />

    <div class="mcp__filters">
      <DsSearchInput
        v-model="query"
        :label="translate('mcp.search.label')"
        :placeholder="translate('mcp.search.placeholder')"
      />
      <DsSelect
        v-if="activeTab === 'servers'"
        v-model="serverStateFilter"
        :label="translate('mcp.filter.state')"
        :options="stateOptions"
        size="sm"
      />
      <DsTooltip
        v-if="activeTab === 'servers' && pendingSessions > 0"
        :label="translate('mcp.partial.tooltip', { responded: controller.servers.value.length - pendingSessions, total: controller.servers.value.length })"
      >
        <DsBadge :label="translate('mcp.partial.badge')" variant="neutral" :truncate="false" />
      </DsTooltip>
    </div>

    <div v-if="controller.loading.value" class="mcp__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="controller.loadFailed.value && controller.exposure.value.length === 0 && controller.servers.value.length === 0"
      :title="translate('mcp.error.title')"
      :retry-label="translate('ds.common.retry')"
      @retry="controller.load()"
    />

    <DsEmptyState
      v-else-if="controller.isEmpty.value"
      :title="translate('mcp.empty.title')"
      :description="translate('mcp.empty.description')"
      icon="mcp"
      :action-label="translate('mcp.empty.action')"
      primary-action
      @action="router.navigate('/plugins')"
    />

    <template v-else>
      <McpExposureTab
        v-if="activeTab === 'exposure'"
        :rows="filteredExposure"
        :total="controller.exposure.value.length"
        @open="openExposure"
        @navigate="router.navigate($event)"
      />
      <McpServersTab
        v-else-if="activeTab === 'servers'"
        :rows="filteredServers"
        :total="controller.servers.value.length"
        @open="openServer"
        @navigate="router.navigate($event)"
      />
      <McpClientsTab
        v-else-if="activeTab === 'clients'"
        :rows="filteredClients"
        :total="controller.clients.value.length"
        @revoke="askRevoke"
        @navigate="router.navigate($event)"
      />
      <McpErrorsTab
        v-else
        :rows="filteredErrors"
        @navigate="router.navigate($event)"
      />
    </template>

    <McpExposureDetailPanel
      :open="controller.detail.value !== null || controller.detailLoading.value || controller.detailError.value !== null"
      :detail="controller.detail.value"
      :loading="controller.detailLoading.value"
      :error="controller.detailError.value"
      @close="controller.closeDetail()"
      @navigate="router.navigate($event)"
    />

    <McpServerDetailPanel
      :open="selectedServer !== null"
      :server="selectedServer"
      :errors="controller.errors.value"
      @close="closeServersDetail"
      @navigate="router.navigate($event)"
      @stop="askStop"
      @reconnect="askReconnect"
    />

    <DsConfirmationDialog
      :open="pending !== null"
      :title="dialogTitle"
      :description="dialogDescription"
      :confirm-label="dialogConfirm"
      @confirm="confirmPending"
      @cancel="pending = null"
    />
  </section>
</template>

<style scoped>
.mcp {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.mcp__header {
  display: flex;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  align-items: flex-start;
  flex-wrap: wrap;
}

.mcp__title {
  margin: 0;
  font-size: var(--orbit-type-title-size);
  line-height: var(--orbit-type-title-line-height);
  color: var(--orbit-color-text-primary);
}

.mcp__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
}

.mcp__header-tools {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
}

.mcp__gateway-name {
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-sm-size);
  color: var(--orbit-color-text-muted);
}

.mcp__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}

.mcp__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
</style>
