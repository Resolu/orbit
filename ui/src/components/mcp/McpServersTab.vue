<script setup lang="ts">
/**
 * External servers tab (prompt 08-03, ui 10 §4, CUI-1001/1002).
 *
 * One row per plugin session (MCP-CONS-002). The state follows
 * CONN-001..003: `connected` / `disconnected` / `reconnecting` plus the
 * attempt counter. A disconnected row is kept — never removed (CONN-002).
 */
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import { functionalStateOf } from '@/services/mcp'
import type { McpServer } from '@/types/mcp'

defineProps<{ rows: McpServer[]; total: number }>()
const emit = defineEmits<{ open: [row: McpServer]; navigate: [path: string] }>()

const COLUMNS: TableColumn[] = [
  { key: 'server', label: translate('mcp.column.server'), priority: 'primary', mono: true },
  { key: 'consumer', label: translate('mcp.column.consumer'), priority: 'primary' },
  { key: 'transport', label: translate('mcp.column.transport'), priority: 'secondary' },
  { key: 'state', label: translate('mcp.column.state'), priority: 'primary' },
  { key: 'tools', label: translate('mcp.column.tools'), priority: 'secondary' },
  { key: 'errors', label: translate('mcp.column.errors24h'), priority: 'secondary' },
]

function rowOf(row: Record<string, unknown>): McpServer {
  return row as unknown as McpServer
}

function stateText(row: McpServer): string {
  const base = translate(
    row.state === 'connected'
      ? 'ds.connection.connected'
      : row.state === 'reconnecting'
        ? 'ds.connection.reconnecting'
        : 'ds.connection.disconnected',
  )
  if (row.state === 'reconnecting' && row.attempts > 0) {
    return `${base} (${row.attempts})`
  }
  return base
}
</script>

<template>
  <div class="mcp-tab" data-tab="servers">
    <p class="mcp-tab__legend">{{ translate('mcp.servers.legend') }}</p>
    <DsAlert
      v-if="rows.some((row) => row.retained)"
      level="info"
      :title="translate('mcp.servers.retained.title')"
      :description="translate('mcp.servers.retained.description')"
    />
    <DsEmptyState
      v-if="total === 0"
      :title="translate('mcp.servers.empty.title')"
      :description="translate('mcp.servers.empty.description')"
      icon="mcp"
    />
    <DsEmptyState
      v-else-if="rows.length === 0"
      :title="translate('mcp.empty.filteredTitle')"
      :description="translate('mcp.empty.filteredDescription')"
      icon="search"
    />
    <DsTable v-else :label="translate('mcp.servers.label')" :columns="COLUMNS" :rows="rows as unknown as Record<string, unknown>[]" row-key="session_id">
      <template #cell-server="{ row }">
        <button type="button" class="mcp-link" @click="emit('open', rowOf(row))">
          <span class="mcp-mono">{{ rowOf(row).server }}</span>
        </button>
        <DsBadge v-if="rowOf(row).transport === 'http'" label="HTTP" variant="mono" :truncate="false" />
      </template>
      <template #cell-consumer="{ row }">
        <DsRefDisplay
          :value="rowOf(row).plugin_name ?? rowOf(row).plugin_id"
          :link="`/plugins/${encodeURIComponent(rowOf(row).plugin_id)}`"
          @navigate="emit('navigate', $event)"
        />
      </template>
      <template #cell-transport="{ row }">
        <span class="mcp-mono">{{ rowOf(row).transport }}</span>
      </template>
      <template #cell-state="{ row }">
        <DsStatusIndicator
          :state="functionalStateOf(rowOf(row).state)"
          :object="rowOf(row).server"
          :label="stateText(rowOf(row))"
        />
      </template>
      <template #cell-tools="{ row }">
        <span v-if="rowOf(row).tools === null" class="mcp-muted">—</span>
        <span v-else class="mcp-numeric">{{ rowOf(row).tools?.length ?? 0 }}</span>
      </template>
      <template #cell-errors="{ row }">
        <span class="mcp-numeric">{{ rowOf(row).errors_24h }}</span>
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

.mcp-tab__legend {
  margin: 0;
  color: var(--orbit-color-text-muted);
}

.mcp-link {
  background: none;
  border: 0;
  padding: 0;
  color: var(--orbit-color-accent-text);
  cursor: pointer;
  text-align: left;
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
