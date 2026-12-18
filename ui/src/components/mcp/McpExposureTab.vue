<script setup lang="ts">
/**
 * Exposure tab (prompt 08-03, ui 10 §2-§3, CUI-1001).
 *
 * The surface Orbit itself serves through `orbit-mcp`, one row per serving
 * provider. It is visually and structurally distinct from the external
 * servers tab: this table never mixes a consumed third-party server.
 */
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import { exposureStateOf } from '@/services/mcp'
import type { McpExposure } from '@/types/mcp'

defineProps<{ rows: McpExposure[]; total: number }>()
const emit = defineEmits<{ open: [row: McpExposure]; navigate: [path: string] }>()

const COLUMNS: TableColumn[] = [
  { key: 'interface', label: translate('mcp.column.interface'), priority: 'primary', mono: true },
  { key: 'provider', label: translate('mcp.column.provider'), priority: 'primary' },
  { key: 'tools', label: translate('mcp.column.tools'), priority: 'secondary' },
  { key: 'resources', label: translate('mcp.column.resources'), priority: 'secondary' },
  { key: 'prompts', label: translate('mcp.column.prompts'), priority: 'secondary' },
  { key: 'status', label: translate('mcp.column.state'), priority: 'primary' },
]

function rowOf(row: Record<string, unknown>): McpExposure {
  return row as unknown as McpExposure
}

function interfaceRef(row: McpExposure): string {
  return `mcp:${row.plugin_id}`
}

function statusLabel(status: McpExposure['status']): string {
  return translate(
    status === 'available'
      ? 'mcp.exposure.status.available'
      : status === 'paused'
        ? 'mcp.exposure.status.paused'
        : 'mcp.exposure.status.withdrawn',
  )
}
</script>

<template>
  <div class="mcp-tab" data-tab="exposure">
    <p class="mcp-tab__legend">{{ translate('mcp.exposure.legend') }}</p>
    <DsEmptyState
      v-if="total === 0"
      :title="translate('mcp.exposure.empty.title')"
      :description="translate('mcp.exposure.empty.description')"
      icon="mcp"
      :action-label="translate('mcp.exposure.empty.action')"
      primary-action
      @action="emit('navigate', '/plugins')"
    />
    <DsEmptyState
      v-else-if="rows.length === 0"
      :title="translate('mcp.empty.filteredTitle')"
      :description="translate('mcp.empty.filteredDescription')"
      icon="search"
    />
    <DsTable v-else :label="translate('mcp.exposure.label')" :columns="COLUMNS" :rows="rows as unknown as Record<string, unknown>[]" row-key="plugin_id">
      <template #cell-interface="{ row }">
        <button type="button" class="mcp-link" @click="emit('open', rowOf(row))">
          <span class="mcp-mono">{{ interfaceRef(rowOf(row)) }}</span>
        </button>
      </template>
      <template #cell-provider="{ row }">
        <DsRefDisplay
          :value="rowOf(row).provider.plugin_name ?? rowOf(row).plugin_id"
          :link="`/plugins/${encodeURIComponent(rowOf(row).plugin_id)}`"
          @navigate="emit('navigate', $event)"
        />
      </template>
      <template #cell-tools="{ row }">
        <span class="mcp-numeric">{{ rowOf(row).tools }}</span>
      </template>
      <template #cell-resources="{ row }">
        <span class="mcp-numeric">{{ rowOf(row).resources }}</span>
      </template>
      <template #cell-prompts="{ row }">
        <span class="mcp-numeric">{{ rowOf(row).prompts }}</span>
      </template>
      <template #cell-status="{ row }">
        <DsStatusIndicator
          :state="exposureStateOf(rowOf(row).status)"
          :object="rowOf(row).plugin_id"
          :label="statusLabel(rowOf(row).status)"
        />
      </template>
    </DsTable>
    <DsBadge v-if="total > 0" :label="translate('mcp.exposure.count', { count: total })" variant="neutral" />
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
</style>
