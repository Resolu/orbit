<script lang="ts">
/**
 * DsConsumerAccessList — Shared Component "Consumer Access List"
 * (UI-EVOL-04, design-system/components/shared.md §2, SHARED-001/002).
 *
 * The « consommateur × état d'autorisation × action » table reused as-is
 * by several pages: the tool detail « Accès par consommateur » (ui 06
 * §3, CUI-603), the capability detail (ui 07 §3) and the permissions views
 * (ui 08). Implemented **once** here — a divergent per-page table would be
 * a blocking defect (SHARED-002/CUI-1602).
 *
 * Contract (shared.md §2):
 * - columns: consumer (Ref Display), capability (Ref Display — optional
 *   `capabilityRef` prop for the multi-capability contexts of ui 08),
 *   authorization state (Status Indicator — COLOR-STATE-* only), last
 *   audited usage (optional, ui 06 §3), actions right-aligned;
 * - states: loading (Skeleton), empty (EMPTY-003 with the contextual
 *   « Grant access » action), read-only variant (`readonly`, disabled
 *   source plugin, UI-DEC-V05);
 * - interactions: the component only **emits** — every state change goes
 *   through the Core administration API and the revocatory ones through
 *   a confirmation owned by the consuming page (CONFIRM-*, CUI-1701);
 * - responsive: the state column collapses to its glyph + tooltip
 *   (A11Y-003) and rows are never hidden — a disabled source renders a
 *   disabled row with its explanation (UI-DEC-P04).
 */
import type { ToolConsumer } from '@/types/core-api'

/** One normalized row of the list (the neutral contract of phase 08). */
export interface ConsumerAccessRow {
  consumer: string
  state: 'granted' | 'request_pending' | 'not_authorized'
  grantId: string | null
  requestId: string | null
  reason: string | null
  lastInvocation: { ts: string; action: string } | null
}

/** Normalize the Core tool-consumer projection into a display row. */
export function toConsumerAccessRow(consumer: ToolConsumer): ConsumerAccessRow {
  return {
    consumer: consumer.consumer,
    state: consumer.state,
    grantId: consumer.grant_id,
    requestId: consumer.request_id,
    reason: consumer.reason,
    lastInvocation:
      consumer.last_invocation === null
        ? null
        : { ts: consumer.last_invocation.ts, action: consumer.last_invocation.action },
  }
}

export default { name: 'DsConsumerAccessList' }
</script>

<script setup lang="ts">
import { computed } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { FunctionalState, TableColumn } from '@/components/ds/types'
import { consumerUiState } from '@/services/tools'
import { translate } from '@/i18n'
import { formatRelativeTime } from '@/utils/time'

const props = withDefaults(
  defineProps<{
    rows: readonly ConsumerAccessRow[]
    loading?: boolean
    /** Shown as a dedicated column when provided (ui 08 contexts). */
    capabilityRef?: string | null
    /** « Dernier usage » column (ui 06 §3) — hidden by default. */
    showLastUsage?: boolean
    /** Read-only variant: no actions, disabled-looking rows (UI-DEC-V05). */
    readonly?: boolean
    /** Contextual action of the empty state (EMPTY-003). */
    emptyActionLabel?: string
    ariaLabel?: string
  }>(),
  { loading: false, capabilityRef: null, showLastUsage: false, readonly: false, emptyActionLabel: '', ariaLabel: '' },
)

const emit = defineEmits<{
  grant: [consumer: string]
  revoke: [consumer: string, grantId: string | null]
  navigate: [path: string]
  emptyAction: []
}>()

const columns = computed<TableColumn[]>(() => {
  const list: TableColumn[] = [
    { key: 'consumer', label: translate('tools.access.column.consumer'), priority: 'primary', mono: true },
  ]
  if (props.capabilityRef !== null) {
    list.push({ key: 'capability', label: translate('tools.access.column.capability'), priority: 'primary', mono: true })
  }
  list.push({ key: 'state', label: translate('tools.access.column.state'), priority: 'primary' })
  if (props.showLastUsage) {
    list.push({ key: 'lastUsage', label: translate('tools.access.column.lastUsage'), priority: 'secondary' })
  }
  if (!props.readonly) {
    list.push({ key: 'actions', label: translate('ds.table.actions'), align: 'right' })
  }
  return list
})

const tableRows = computed<Record<string, unknown>[]>(() =>
  props.rows.map((row) => row as unknown as Record<string, unknown>),
)

function rowOf(row: Record<string, unknown>): ConsumerAccessRow {
  return row as unknown as ConsumerAccessRow
}

function consumerLink(consumer: string): string | null {
  return consumer.startsWith('plugin:') && consumer !== 'plugin:'
    ? `/plugins/${encodeURIComponent(consumer.slice('plugin:'.length))}`
    : null
}

function stateLabel(state: ConsumerAccessRow['state']): string {
  if (state === 'granted') return translate('tools.access.state.granted')
  if (state === 'request_pending') return translate('tools.access.state.request_pending')
  return translate('tools.access.state.not_authorized')
}

function stateUi(state: ConsumerAccessRow['state']): FunctionalState {
  return consumerUiState(state)
}

function lastUsageLabel(row: ConsumerAccessRow): string {
  if (row.lastInvocation === null) return '—'
  return formatRelativeTime(row.lastInvocation.ts)
}

function lastUsageTooltip(row: ConsumerAccessRow): string {
  if (row.lastInvocation === null) return translate('tools.access.lastUsage.none')
  return `${row.lastInvocation.action} · ${row.lastInvocation.ts}`
}
</script>

<template>
  <div class="ds-consumer-access" :data-readonly="props.readonly ? 'true' : 'false'">
    <div v-if="props.loading" class="ds-consumer-access__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-8)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-8)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-8)" />
    </div>

    <DsEmptyState
      v-else-if="props.rows.length === 0"
      :title="translate('tools.access.empty.title')"
      :description="translate('tools.access.empty.description')"
      icon="permissions"
      :action-label="props.emptyActionLabel"
      primary-action
      @action="emit('emptyAction')"
    />

    <DsTable
      v-else
      :label="props.ariaLabel || translate('tools.access.title')"
      :columns="columns"
      :rows="tableRows"
      row-key="consumer"
    >
      <template #cell-consumer="{ row }">
        <DsRefDisplay
          :value="rowOf(row).consumer"
          :link="consumerLink(rowOf(row).consumer)"
          @navigate="emit('navigate', $event)"
        />
      </template>

      <template #cell-capability>
        <DsRefDisplay :value="props.capabilityRef ?? ''" />
      </template>

      <template #cell-state="{ row }">
        <DsTooltip :label="stateLabel(rowOf(row).state)">
          <DsStatusIndicator
            :state="stateUi(rowOf(row).state)"
            :object="rowOf(row).consumer"
            :label="stateLabel(rowOf(row).state)"
          />
        </DsTooltip>
      </template>

      <template #cell-lastUsage="{ row }">
        <DsTooltip :label="lastUsageTooltip(rowOf(row))">
          <span class="ds-consumer-access__usage">{{ lastUsageLabel(rowOf(row)) }}</span>
        </DsTooltip>
      </template>

      <template #cell-actions="{ row }">
        <div class="ds-consumer-access__actions">
          <DsButton
            v-if="rowOf(row).state === 'granted'"
            variant="secondary"
            size="sm"
            @click="emit('revoke', rowOf(row).consumer, rowOf(row).grantId)"
          >
            {{ translate('tools.access.action.revoke') }}
          </DsButton>
          <DsButton
            v-else
            variant="primary"
            size="sm"
            :disabled="rowOf(row).state === 'request_pending' && rowOf(row).requestId === null"
            @click="emit('grant', rowOf(row).consumer)"
          >
            {{ translate('tools.access.action.grant') }}
          </DsButton>
        </div>
      </template>
    </DsTable>
  </div>
</template>

<style scoped>
.ds-consumer-access {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.ds-consumer-access__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.ds-consumer-access__usage {
  font-variant-numeric: tabular-nums;
  color: var(--orbit-color-text-muted);
}

.ds-consumer-access__actions {
  display: inline-flex;
  gap: var(--orbit-space-2);
}
</style>
