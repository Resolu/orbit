<script setup lang="ts">
/**
 * Tool detail side panel (prompt 06-03, ui 06 §3, CUI-603/604).
 *
 * Read-only projection of the Core detail: contract fields, the declared
 * schemas in collapsed Code Blocks (CAP-002 — only declared contracts are
 * shown), the provider link (plugin detail or the distinct `core` badge,
 * DEC-P12) and the « Accès par consommateur » section rendered by the
 * shared Consumer Access List (SHARED-001/002). Grant/revoke are emitted
 * to the page — every effect is applied and journalised Core-side
 * (CUI-105/PERM-002), the confirmation flows belong to the page.
 * The audit cross-link opens the read-only history of /permissions
 * (CUI-805) — no audit data is ever copied here.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import DsConsumerAccessList, {
  toConsumerAccessRow,
} from '@/components/shared/DsConsumerAccessList.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { toolAvailabilityUiState } from '@/services/tools'
import { translate } from '@/i18n'
import { formatRelativeTime } from '@/utils/time'
import type { ToolConsumer, ToolDetail } from '@/types/core-api'

import ToolRiskBadge from './ToolRiskBadge.vue'

const props = defineProps<{
  open: boolean
  detail: ToolDetail | null
  loading: boolean
  error: string | null
}>()

const emit = defineEmits<{
  close: []
  navigate: [path: string]
  grant: [consumer: string]
  revoke: [consumer: string, grantId: string | null]
}>()

const details = computed<KeyValueItem[]>(() => {
  const d = props.detail
  if (!d) return []
  return [
    { label: translate('tools.detail.version'), value: d.version ?? `v${d.major}` },
    { label: translate('tools.detail.risk'), value: '' },
    { label: translate('tools.detail.audited'), value: translate(d.audited ? 'ds.common.yes' : 'ds.common.no') },
    { label: translate('tools.detail.timeout'), value: `${d.timeout_default}s` },
    { label: translate('tools.detail.idempotent'), value: translate(d.idempotent ? 'ds.common.yes' : 'ds.common.no') },
  ]
})

const consumers = computed(() =>
  (props.detail?.consumers ?? []).map((consumer: ToolConsumer) => toConsumerAccessRow(consumer)),
)

const providerLink = computed(() => {
  const d = props.detail
  if (!d || d.provider.is_core) return null
  return `/plugins/${encodeURIComponent(d.provider.plugin_id)}`
})

const hasContract = computed(() => {
  const d = props.detail
  if (!d) return false
  return Object.keys(d.input_schema).length > 0 || Object.keys(d.output_schema).length > 0
})

function contractValue(schema: Record<string, unknown>): string {
  if (!schema || Object.keys(schema).length === 0) return ''
  return JSON.stringify(schema, null, 2)
}

function onGrant(consumer: string): void {
  emit('grant', consumer)
}

function onRevoke(consumer: string, grantId: string | null): void {
  emit('revoke', consumer, grantId)
}
</script>

<template>
  <DsSidePanel
    :open="props.open"
    :title="props.detail ? `${translate('tools.detail.title')} — ${props.detail.name}` : translate('tools.detail.title')"
    @close="emit('close')"
  >
    <div v-if="props.loading" class="tool-detail__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-10)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-10)" />
    </div>

    <DsErrorState
      v-else-if="props.error"
      :title="props.error"
      :retry-label="translate('ds.common.retry')"
      @retry="emit('navigate', '/tools')"
    />

    <div v-else-if="props.detail" class="tool-detail">
      <div class="tool-detail__header">
        <DsRefDisplay :value="props.detail.ref" />
        <div class="tool-detail__header-badges">
          <ToolRiskBadge :risk="props.detail.risk" />
        </div>
      </div>

      <!-- CUI-104: availability and authorization stay two distinct axes. -->
      <section class="tool-detail__section">
        <h3 class="tool-detail__subtitle">{{ translate('tools.detail.availability') }}</h3>
        <DsTooltip
          :label="`${props.detail.availability.label}${props.detail.availability.reason ? ` — ${props.detail.availability.reason}` : ''}`"
        >
          <DsStatusIndicator
            :state="toolAvailabilityUiState(props.detail)"
            :object="props.detail.name"
            :label="props.detail.availability.label"
          />
        </DsTooltip>
        <p v-if="props.detail.availability.updated_at" class="tool-detail__muted">
          {{ formatRelativeTime(props.detail.availability.updated_at) }} ({{ props.detail.availability.updated_at }})
        </p>
      </section>

      <!-- CUI-1705/TYPO-007: plugin text is plain, escaped, truncated. -->
      <p v-if="props.detail.description" class="tool-detail__description">
        {{ props.detail.description }}
      </p>

      <DsKeyValueList :items="details" />

      <section class="tool-detail__section">
        <h3 class="tool-detail__subtitle">{{ translate('tools.detail.provider') }}</h3>
        <div class="tool-detail__row">
          <template v-if="providerLink !== null">
            <DsRefDisplay
              :value="props.detail.provider.plugin_name ?? props.detail.provider.plugin_id"
              :link="providerLink"
              @navigate="emit('navigate', $event)"
            />
            <DsBadge :label="props.detail.provider.plugin_state" variant="mono" />
          </template>
          <template v-else>
            <DsBadge :label="translate('tools.provider.core')" variant="accent" />
            <span class="tool-detail__muted">{{ translate('tools.provider.core.description') }}</span>
          </template>
        </div>
      </section>

      <section class="tool-detail__section">
        <h3 class="tool-detail__subtitle">{{ translate('tools.detail.contract') }}</h3>
        <DsAlert v-if="!hasContract" level="info" :title="translate('capabilities.detail.contract.none')" />
        <template v-else>
          <details class="tool-detail__contract">
            <summary>{{ translate('capabilities.detail.contract.input') }}</summary>
            <DsCodeBlock v-if="contractValue(props.detail.input_schema)" :code="contractValue(props.detail.input_schema)" language="json" />
            <p v-else class="tool-detail__muted">{{ translate('capabilities.detail.contract.partial') }}</p>
          </details>
          <details class="tool-detail__contract">
            <summary>{{ translate('capabilities.detail.contract.output') }}</summary>
            <DsCodeBlock v-if="contractValue(props.detail.output_schema)" :code="contractValue(props.detail.output_schema)" language="json" />
            <p v-else class="tool-detail__muted">{{ translate('capabilities.detail.contract.partial') }}</p>
          </details>
        </template>
      </section>

      <!-- CUI-603: the consumer access union (SHARED-002 — one shared
           implementation, never a per-page table). -->
      <section class="tool-detail__section">
        <h3 class="tool-detail__subtitle">{{ translate('tools.access.title') }}</h3>
        <p class="tool-detail__muted">{{ translate('tools.access.description') }}</p>
        <DsConsumerAccessList
          :rows="consumers"
          :loading="props.loading"
          :show-last-usage="true"
          :empty-action-label="translate('tools.access.action.grantAccess')"
          @grant="onGrant"
          @revoke="onRevoke"
          @navigate="emit('navigate', $event)"
          @empty-action="emit('grant', '')"
        />
      </section>

      <div class="tool-detail__actions">
        <DsButton variant="secondary" @click="emit('navigate', '/permissions?tab=audit')">
          {{ translate('tools.detail.actions.audit') }}
        </DsButton>
      </div>
    </div>
  </DsSidePanel>
</template>

<style scoped>
.tool-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-4);
}

.tool-detail__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-4);
}

.tool-detail__header {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  flex-wrap: wrap;
}

.tool-detail__header-badges {
  display: inline-flex;
  gap: var(--orbit-space-2);
  align-items: center;
}

.tool-detail__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.tool-detail__subtitle {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.tool-detail__row {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  flex-wrap: wrap;
}

.tool-detail__muted {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.tool-detail__description {
  margin: 0;
  color: var(--orbit-color-text-primary);
}

.tool-detail__contract summary {
  cursor: pointer;
  color: var(--orbit-color-text-primary);
  margin-bottom: var(--orbit-space-2);
}

.tool-detail__actions {
  display: flex;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
  padding-top: var(--orbit-space-2);
}
</style>
