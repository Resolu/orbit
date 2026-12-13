<script setup lang="ts">
/**
 * Clients tab (prompt 08-03, ui 10 §5, OQ-05).
 *
 * Principals `mcp-client:<name>`: transport, token envelope (mask only),
 * grants and last use. The token value never exists in the payload; in v1
 * (stdio loopback) there is no token at all and the revoke action revokes
 * the client's grants.
 */
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import { formatRelativeTime } from '@/utils/time'
import type { McpClient } from '@/types/mcp'

defineProps<{ rows: McpClient[]; total: number }>()
const emit = defineEmits<{ revoke: [client: McpClient]; navigate: [path: string] }>()

const COLUMNS: TableColumn[] = [
  { key: 'client', label: translate('mcp.column.client'), priority: 'primary' },
  { key: 'transport', label: translate('mcp.column.transport'), priority: 'secondary' },
  { key: 'token', label: translate('mcp.column.token'), priority: 'secondary' },
  { key: 'grants', label: translate('mcp.column.grants'), priority: 'secondary' },
  { key: 'lastUsed', label: translate('mcp.column.lastUsed'), priority: 'secondary' },
  { key: 'state', label: translate('mcp.column.state'), priority: 'primary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): McpClient {
  return row as unknown as McpClient
}

function stateLabel(state: McpClient['state']): string {
  return translate(
    state === 'active'
      ? 'mcp.client.state.active'
      : state === 'revoked'
        ? 'mcp.client.state.revoked'
        : 'mcp.client.state.inactive',
  )
}
</script>

<template>
  <div class="mcp-tab" data-tab="clients">
    <DsAlert
      level="info"
      :title="translate('mcp.clients.defaultRefusal.title')"
      :description="translate('mcp.clients.defaultRefusal.description')"
    />
    <DsEmptyState
      v-if="total === 0"
      :title="translate('mcp.clients.empty.title')"
      :description="translate('mcp.clients.empty.description')"
      icon="mcp"
    />
    <DsTable v-else :label="translate('mcp.clients.label')" :columns="COLUMNS" :rows="rows as unknown as Record<string, unknown>[]" row-key="name">
      <template #cell-client="{ row }">
        <DsRefDisplay
          :value="rowOf(row).principal"
          :link="`/permissions?consumer=${encodeURIComponent(rowOf(row).principal)}`"
          @navigate="emit('navigate', $event)"
        />
      </template>
      <template #cell-transport="{ row }">
        <span class="mcp-mono">{{ rowOf(row).transport }}</span>
      </template>
      <template #cell-token="{ row }">
        <!-- CUI-1003/OQ-05: a mask only, never a value. -->
        <DsBadge
          v-if="rowOf(row).token.present"
          :label="rowOf(row).token.masked ?? '••••••'"
          variant="mono"
          :truncate="false"
        />
        <span v-else class="mcp-muted">{{ translate('mcp.client.noToken') }}</span>
      </template>
      <template #cell-grants="{ row }">
        <span class="mcp-numeric">{{ rowOf(row).grants_active }} / {{ rowOf(row).grants_total }}</span>
      </template>
      <template #cell-lastUsed="{ row }">
        <span v-if="rowOf(row).last_used === null" class="mcp-muted">—</span>
        <span v-else :title="rowOf(row).last_used ?? ''">{{ formatRelativeTime(rowOf(row).last_used ?? '') }}</span>
      </template>
      <template #cell-state="{ row }">
        <DsBadge
          :label="stateLabel(rowOf(row).state)"
          variant="status"
          :state="
            rowOf(row).state === 'active'
              ? 'completed'
              : rowOf(row).state === 'revoked'
                ? 'failed'
                : 'offline'
          "
          :truncate="false"
        />
      </template>
      <template #cell-actions="{ row }">
        <DsButton
          variant="ghost"
          size="sm"
          :disabled="rowOf(row).state !== 'active' || !rowOf(row).token.revocable"
          @click="emit('revoke', rowOf(row))"
        >
          {{ translate('mcp.client.revoke') }}
        </DsButton>
      </template>
    </DsTable>
  </div>
</template>

<style scoped>
.mcp-tab {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.mcp-mono,
.mcp-numeric {
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-sm-size);
}

.mcp-numeric {
  font-variant-numeric: tabular-nums;
}

.mcp-muted {
  color: var(--orbit-color-text-muted);
}
</style>
