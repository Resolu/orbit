<script setup lang="ts">
/**
 * Errors tab (prompt 08-03, ui 10 §6, arch. 13 §7).
 *
 * Aggregated MCP errors with their canonical mapping. Every row shows the
 * mapped Orbit code: a refusal is never silent and never hidden behind a
 * raw MCP error name.
 */
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import { MCP_ERROR_MAPPING } from '@/services/mcp'
import { formatRelativeTime } from '@/utils/time'
import type { McpError } from '@/types/mcp'

defineProps<{ rows: McpError[] }>()
const emit = defineEmits<{ navigate: [path: string] }>()

const COLUMNS: TableColumn[] = [
  { key: 'time', label: translate('mcp.errors.column.time'), priority: 'primary' },
  { key: 'plugin', label: translate('mcp.errors.column.plugin'), priority: 'primary' },
  { key: 'connection', label: translate('mcp.errors.column.connection'), priority: 'secondary', mono: true },
  { key: 'code', label: translate('mcp.errors.column.code'), priority: 'primary' },
  { key: 'mcpError', label: translate('mcp.errors.column.mcpError'), priority: 'secondary', mono: true },
  { key: 'logs', label: translate('mcp.errors.column.logs'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): McpError {
  return row as unknown as McpError
}

function logsPath(row: McpError): string {
  const query = row.plugin_id ?? row.server ?? row.orbit_code
  return `/logs?q=${encodeURIComponent(query)}`
}
</script>

<template>
  <div class="mcp-tab" data-tab="errors">
    <div class="mcp-legend" role="note">
      <span class="mcp-legend__title">{{ translate('mcp.errors.mapping.title') }}</span>
      <span v-for="item in MCP_ERROR_MAPPING" :key="item.mcp" class="mcp-legend__item">
        <span class="mcp-mono">{{ item.mcp }}</span>
        →
        <span class="mcp-mono">{{ item.orbit }}</span>
      </span>
    </div>
    <DsEmptyState
      v-if="rows.length === 0"
      :title="translate('mcp.errors.empty.title')"
      :description="translate('mcp.errors.empty.description')"
      icon="monitoring"
    />
    <DsTable v-else :label="translate('mcp.errors.label')" :columns="COLUMNS" :rows="rows as unknown as Record<string, unknown>[]" row-key="timestamp">
      <template #cell-time="{ row }">
        <span :title="rowOf(row).timestamp">{{ formatRelativeTime(rowOf(row).timestamp) }}</span>
      </template>
      <template #cell-plugin="{ row }">
        <DsRefDisplay
          v-if="rowOf(row).plugin_id"
          :value="rowOf(row).plugin_id ?? ''"
          :link="`/plugins/${encodeURIComponent(rowOf(row).plugin_id ?? '')}`"
          @navigate="emit('navigate', $event)"
        />
        <span v-else class="mcp-muted">—</span>
      </template>
      <template #cell-connection="{ row }">
        <span class="mcp-mono">{{ rowOf(row).server ?? 'orbit-mcp' }}</span>
        <span v-if="rowOf(row).session_id" class="mcp-muted"> / {{ rowOf(row).session_id?.slice(0, 8) }}</span>
      </template>
      <template #cell-code="{ row }">
        <DsBadge :label="rowOf(row).orbit_code" variant="status" state="failed" :truncate="false" />
      </template>
      <template #cell-mcpError="{ row }">
        <span v-if="rowOf(row).mcp_error" class="mcp-mono">{{ rowOf(row).mcp_error }}</span>
        <span v-else class="mcp-muted">{{ rowOf(row).result }}</span>
      </template>
      <template #cell-logs="{ row }">
        <button type="button" class="mcp-link" @click="emit('navigate', logsPath(rowOf(row)))">
          {{ translate('mcp.errors.openLogs') }}
        </button>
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

.mcp-legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-2) var(--orbit-space-3);
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-sm);
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-caption-size);
}

.mcp-legend__title {
  color: var(--orbit-color-text-primary);
  font-weight: var(--orbit-type-weight-medium);
}

.mcp-legend__item {
  display: inline-flex;
  gap: var(--orbit-space-1);
  align-items: center;
}

.mcp-mono {
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-sm-size);
}

.mcp-link {
  background: none;
  border: 0;
  padding: 0;
  color: var(--orbit-color-accent-text);
  cursor: pointer;
}

.mcp-muted {
  color: var(--orbit-color-text-muted);
}
</style>
