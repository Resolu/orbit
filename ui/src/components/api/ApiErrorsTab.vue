<script setup lang="ts">
/**
 * « Erreurs récentes » tab (ui 09 §4, CUI-903).
 *
 * Aggregated API errors projected from the Core diagnostic logs (same source
 * as monitoring, filtered on the API domain): canonical code, copyable
 * `request_id`, plugin and route. Filters by code and plugin. The raw
 * exception is only ever in a collapsed Code Block (ERR-002/003) and is not
 * even rendered until the technical details are explicitly expanded.
 */
import { ref } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { SelectOption, TableColumn } from '@/components/ds/types'
import { translate } from '@/i18n'
import type { ApiErrorRow } from '@/types/api-gateway'
import { maskText } from '@/utils/secrets-masking'

const props = defineProps<{
  rows: readonly ApiErrorRow[]
  filtered: readonly ApiErrorRow[]
  codeOptions: readonly SelectOption[]
  pluginOptions: readonly SelectOption[]
}>()

const code = defineModel<string>('code', { default: '' })
const plugin = defineModel<string>('plugin', { default: '' })

const emit = defineEmits<{ navigate: [path: string] }>()

const expanded = ref<Set<string>>(new Set())

function toggleTechnical(id: string): void {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

const COLUMNS: TableColumn[] = [
  { key: 'timestamp', label: translate('api.errors.column.time'), priority: 'primary', mono: true },
  { key: 'route', label: translate('api.errors.column.route'), priority: 'primary' },
  { key: 'code', label: translate('api.errors.column.code'), priority: 'primary' },
  { key: 'requestId', label: translate('api.errors.column.requestId'), priority: 'secondary' },
  { key: 'pluginId', label: translate('api.errors.column.plugin'), priority: 'secondary' },
  { key: 'actions', label: translate('ds.table.actions'), align: 'right' },
]

function rowOf(row: Record<string, unknown>): ApiErrorRow {
  return row as unknown as ApiErrorRow
}
</script>

<template>
  <div class="api-errors">
    <div class="api-errors__filters">
      <DsSelect
        v-model="code"
        :label="translate('api.errors.filter.code')"
        :options="[
          { value: '', label: translate('capabilities.filter.all') },
          ...props.codeOptions,
        ]"
        size="sm"
      />
      <DsSelect
        v-model="plugin"
        :label="translate('api.errors.filter.plugin')"
        :options="[
          { value: '', label: translate('capabilities.filter.all') },
          ...props.pluginOptions,
        ]"
        size="sm"
      />
    </div>

    <DsEmptyState
      v-if="props.rows.length === 0"
      :title="translate('api.errors.empty.title')"
      :description="translate('api.errors.empty.description')"
      icon="api"
    />
    <DsEmptyState
      v-else-if="props.filtered.length === 0"
      :title="translate('api.errors.emptyFiltered.title')"
      :description="translate('api.errors.emptyFiltered.description')"
      icon="search"
    />

    <DsTable
      v-else
      :label="translate('api.errors.title')"
      :columns="COLUMNS"
      :rows="props.filtered as unknown as Record<string, unknown>[]"
      row-key="id"
    >
      <template #cell-timestamp="{ row }">
        <span class="api-errors__time">{{ rowOf(row).timestamp }}</span>
      </template>

      <template #cell-route="{ row }">
        <DsRefDisplay v-if="rowOf(row).route" :value="rowOf(row).route ?? ''" />
        <span v-else>—</span>
      </template>

      <template #cell-code="{ row }">
        <DsBadge :label="rowOf(row).code" variant="mono" :truncate="false" />
        <p class="api-errors__message">{{ maskText(rowOf(row).message) }}</p>
        <template v-if="rowOf(row).technical">
          <button
            type="button"
            class="api-errors__toggle"
            :aria-expanded="expanded.has(rowOf(row).id)"
            @click="toggleTechnical(rowOf(row).id)"
          >
            {{ translate('api.errors.technical') }}
          </button>
          <DsCodeBlock
            v-if="expanded.has(rowOf(row).id)"
            :code="maskText(rowOf(row).technical ?? '')"
            language="text"
          />
        </template>
      </template>

      <template #cell-requestId="{ row }">
        <DsRefDisplay v-if="rowOf(row).requestId" :value="rowOf(row).requestId ?? ''" />
        <span v-else>—</span>
      </template>

      <template #cell-pluginId="{ row }">
        <DsRefDisplay
          v-if="rowOf(row).pluginId"
          :value="rowOf(row).pluginId ?? ''"
          :link="`/plugins/${encodeURIComponent(rowOf(row).pluginId ?? '')}`"
          @navigate="emit('navigate', $event)"
        />
        <span v-else>—</span>
      </template>

      <template #cell-actions="{ row }">
        <div class="api-errors__actions">
          <DsButton
            v-if="rowOf(row).pluginId"
            variant="ghost"
            size="sm"
            @click="emit('navigate', `/plugins/${encodeURIComponent(rowOf(row).pluginId ?? '')}`)"
          >
            {{ translate('api.errors.openPlugin') }}
          </DsButton>
          <DsButton variant="ghost" size="sm" @click="emit('navigate', '/logs')">
            {{ translate('api.errors.openLogs') }}
          </DsButton>
        </div>
      </template>
    </DsTable>
  </div>
</template>

<style scoped>
.api-errors {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.api-errors__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}

.api-errors__time {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.api-errors__message {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
  overflow-wrap: anywhere;
}

.api-errors__toggle {
  margin-top: var(--orbit-space-1);
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
  text-decoration: underline;
}

.api-errors__actions {
  display: inline-flex;
  gap: var(--orbit-space-1);
  justify-content: flex-end;
}
</style>
