<script setup lang="ts">
/**
 * Capability detail side panel (prompt 04-09, ui 07 §3, CUI-703/704).
 * Read-only projection; decisions delegated to the 05-04 flow.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { availabilityUiState, consumerUiState } from '@/services/capabilities'
import { translate } from '@/i18n'
import { formatRelativeTime } from '@/utils/time'
import type { CapabilityConsumer, CapabilityDetail } from '@/types/core-api'

const props = defineProps<{
  open: boolean
  detail: CapabilityDetail | null
  loading: boolean
  error: string | null
}>()

const emit = defineEmits<{
  close: []
  navigate: [path: string]
  decide: [capabilityRef: string, requestId: string | null, mode: 'grant' | 'reject']
}>()

const details = computed<KeyValueItem[]>(() => {
  const d = props.detail
  if (!d) return []
  return [
    { label: translate('capabilities.column.type'), value: d.kind, mono: true },
    { label: translate('capabilities.column.reference'), value: d.ref, mono: true },
    {
      label: translate('capabilities.column.access'),
      value: `${d.access.grants_active} active / ${d.access.requests_pending} pending`,
    },
  ]
})

function consumerLabel(state: CapabilityConsumer['state']): string {
  if (state === 'granted') return translate('capabilities.consumer.state.granted')
  if (state === 'request_pending') return translate('capabilities.consumer.state.request_pending')
  return translate('capabilities.consumer.state.not_authorized')
}

function consumerLink(consumer: string): string | null {
  return consumer.startsWith('plugin:') ? `/plugins/${encodeURIComponent(consumer.slice('plugin:'.length))}` : null
}

function contractValue(schema: Record<string, unknown>): string {
  if (!schema || Object.keys(schema).length === 0) return ''
  return JSON.stringify(schema, null, 2)
}

const hasContract = computed(() => {
  const d = props.detail
  if (!d) return false
  return Object.keys(d.input_schema).length > 0 || Object.keys(d.output_schema).length > 0
})
</script>

<template>
  <DsSidePanel
    :open="props.open"
    :title="props.detail ? `${translate('capabilities.detail.title')} — ${props.detail.ref}` : translate('capabilities.detail.title')"
    @close="emit('close')"
  >
    <div v-if="props.loading" class="cap-detail__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-10)" />
      <DsSkeleton variant="rect" height="var(--orbit-space-10)" />
    </div>

    <DsErrorState
      v-else-if="props.error"
      :title="props.error"
      :retry-label="translate('ds.common.retry')"
      @retry="props.detail && emit('navigate', `/capabilities`)"
    />

    <div v-else-if="props.detail" class="cap-detail">
      <DsKeyValueList :items="details" />

      <section class="cap-detail__section">
        <h3 class="cap-detail__subtitle">{{ translate('capabilities.detail.provider') }}</h3>
        <div class="cap-detail__row">
          <DsRefDisplay
            :value="props.detail.provider.plugin_name ?? props.detail.provider.plugin_id"
            :link="`/plugins/${encodeURIComponent(props.detail.provider.plugin_id)}`"
            @navigate="emit('navigate', $event)"
          />
          <DsBadge :label="props.detail.provider.plugin_state" variant="mono" />
        </div>
      </section>

      <section class="cap-detail__section">
        <h3 class="cap-detail__subtitle">{{ translate('capabilities.detail.availability') }}</h3>
        <DsStatusIndicator
          :state="availabilityUiState(props.detail)"
          :object="props.detail.provider.plugin_id"
          :label="props.detail.availability.label"
        />
        <p v-if="props.detail.availability.reason" class="cap-detail__muted">{{ props.detail.availability.reason }}</p>
        <p v-if="props.detail.availability.updated_at" class="cap-detail__muted">
          {{ formatRelativeTime(props.detail.availability.updated_at) }} ({{ props.detail.availability.updated_at }})
        </p>
      </section>

      <section class="cap-detail__section">
        <h3 class="cap-detail__subtitle">{{ translate('capabilities.detail.consumers') }}</h3>
        <DsEmptyState v-if="props.detail.consumers.length === 0" :title="translate('capabilities.detail.consumers.empty')" />
        <ul v-else class="cap-detail__consumers">
          <li v-for="consumer in props.detail.consumers" :key="consumer.consumer + consumer.state + (consumer.request_id ?? '')" class="cap-detail__consumer">
            <div class="cap-detail__consumer-main">
              <DsRefDisplay
                v-if="consumerLink(consumer.consumer)"
                :value="consumer.consumer"
                :link="consumerLink(consumer.consumer)"
                @navigate="emit('navigate', $event)"
              />
              <DsRefDisplay v-else :value="consumer.consumer" />
              <DsStatusIndicator :state="consumerUiState(consumer.state)" :object="consumer.consumer" :label="consumerLabel(consumer.state)" />
            </div>
            <p v-if="consumer.reason" class="cap-detail__muted">{{ consumer.reason }}</p>
            <div v-if="consumer.state === 'request_pending'" class="cap-detail__consumer-actions">
              <DsButton variant="primary" size="sm" @click="emit('decide', props.detail!.ref, consumer.request_id, 'grant')">
                {{ translate('permissions.requests.decide.grant') }}
              </DsButton>
              <DsButton variant="secondary" size="sm" @click="emit('decide', props.detail!.ref, consumer.request_id, 'reject')">
                {{ translate('permissions.requests.decide.reject') }}
              </DsButton>
            </div>
          </li>
        </ul>
      </section>

      <section class="cap-detail__section">
        <h3 class="cap-detail__subtitle">{{ translate('capabilities.detail.contract') }}</h3>
        <DsAlert v-if="!hasContract" level="info" :title="translate('capabilities.detail.contract.none')" />
        <template v-else>
          <details class="cap-detail__contract">
            <summary>{{ translate('capabilities.detail.contract.input') }}</summary>
            <DsCodeBlock v-if="contractValue(props.detail.input_schema)" :code="contractValue(props.detail.input_schema)" language="json" />
            <p v-else class="cap-detail__muted">{{ translate('capabilities.detail.contract.partial') }}</p>
          </details>
          <details class="cap-detail__contract">
            <summary>{{ translate('capabilities.detail.contract.output') }}</summary>
            <DsCodeBlock v-if="contractValue(props.detail.output_schema)" :code="contractValue(props.detail.output_schema)" language="json" />
            <p v-else class="cap-detail__muted">{{ translate('capabilities.detail.contract.partial') }}</p>
          </details>
        </template>
      </section>

      <section class="cap-detail__section">
        <h3 class="cap-detail__subtitle">{{ translate('capabilities.detail.permissions') }}</h3>
        <p class="cap-detail__muted">{{ translate('capabilities.detail.permissions.description') }}</p>
      </section>

      <div class="cap-detail__actions">
        <DsButton variant="secondary" @click="emit('navigate', '/permissions?tab=audit')">{{ translate('capabilities.detail.actions.audit') }}</DsButton>
        <DsButton variant="tertiary" @click="emit('navigate', `/plugins/${encodeURIComponent(props.detail.provider.plugin_id)}`)">{{ translate('capabilities.detail.actions.provider') }}</DsButton>
      </div>
    </div>
  </DsSidePanel>
</template>

<style scoped>
.cap-detail { display: flex; flex-direction: column; gap: var(--orbit-space-4); padding: var(--orbit-space-4); }
.cap-detail__loading { display: flex; flex-direction: column; gap: var(--orbit-space-2); padding: var(--orbit-space-4); }
.cap-detail__section { display: flex; flex-direction: column; gap: var(--orbit-space-2); }
.cap-detail__subtitle { margin: 0; font-size: var(--orbit-type-label-size); font-weight: var(--orbit-type-label-weight); color: var(--orbit-color-text-muted); text-transform: uppercase; }
.cap-detail__row { display: flex; gap: var(--orbit-space-2); align-items: center; flex-wrap: wrap; }
.cap-detail__muted { margin: 0; color: var(--orbit-color-text-muted); font-size: var(--orbit-type-body-sm-size); }
.cap-detail__consumers { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--orbit-space-3); }
.cap-detail__consumer { display: flex; flex-direction: column; gap: var(--orbit-space-1); padding-bottom: var(--orbit-space-2); border-bottom: 1px solid var(--orbit-color-border-subtle); }
.cap-detail__consumer-main { display: flex; gap: var(--orbit-space-2); align-items: center; flex-wrap: wrap; }
.cap-detail__consumer-actions { margin-top: var(--orbit-space-1); }
.cap-detail__contract summary { cursor: pointer; color: var(--orbit-color-text-primary); margin-bottom: var(--orbit-space-2); }
.cap-detail__actions { display: flex; gap: var(--orbit-space-2); flex-wrap: wrap; padding-top: var(--orbit-space-2); }
</style>
