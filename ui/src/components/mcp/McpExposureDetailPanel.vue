<script setup lang="ts">
/**
 * Side panel of one exposed MCP interface (prompt 08-03, ui 10 §3).
 *
 * Declared tools/resources/prompts (name + description, schemas collapsed
 * behind CODE-001), authorized clients (grants, link to /permissions) and
 * the latest audited calls. The reminder of MCP-AUTH-001 is always shown:
 * the visible surface depends on the client, refusal is the default.
 */
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsLoadingState from '@/components/ds/feedback/DsLoadingState.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import { useViewport } from '@/composables/useViewport'
import { translate } from '@/i18n'
import { exposureStateOf } from '@/services/mcp'
import { formatRelativeTime } from '@/utils/time'
import type { McpEntry, McpExposureDetail } from '@/types/mcp'

withDefaults(
  defineProps<{
    open: boolean
    detail: McpExposureDetail | null
    loading?: boolean
    error?: string | null
  }>(),
  { loading: false, error: null },
)
const emit = defineEmits<{ close: []; navigate: [path: string] }>()

// NAV-001: on compact the detail becomes an overlay over the tab content.
const viewport = useViewport()

const KINDS = ['tool', 'resource', 'prompt'] as const

function entriesOf(detail: McpExposureDetail, kind: (typeof KINDS)[number]): McpEntry[] {
  return detail.entries.filter((entry) => entry.kind === kind)
}

function kindLabel(kind: (typeof KINDS)[number]): string {
  return translate(
    kind === 'tool'
      ? 'mcp.exposure.kind.tools'
      : kind === 'resource'
        ? 'mcp.exposure.kind.resources'
        : 'mcp.exposure.kind.prompts',
  )
}

function schemaText(entry: McpEntry): string {
  return JSON.stringify(entry.input_schema ?? {}, null, 2)
}
</script>

<template>
  <DsSidePanel
    :open="open"
    :title="detail ? `mcp:${detail.plugin_id}` : translate('mcp.exposure.detail.title')"
    :overlay="viewport.regime.value === 'compact'"
    @close="emit('close')"
  >
    <DsLoadingState v-if="loading" :label="translate('mcp.loading')" />
    <DsAlert
      v-else-if="error"
      level="error"
      :title="translate('mcp.exposure.detail.error')"
      :description="translate('mcp.exposure.detail.errorHint')"
    />
    <div v-else-if="detail" class="mcp-detail">
      <section class="mcp-detail__section">
        <button
          type="button"
          class="mcp-link"
          @click="emit('navigate', `/plugins/${encodeURIComponent(detail.plugin_id)}`)"
        >
          {{ detail.provider.plugin_name ?? detail.plugin_id }}
        </button>
        <DsStatusIndicator
          :state="exposureStateOf(detail.status)"
          :object="detail.plugin_id"
          :label="detail.status"
        />
        <p class="mcp-detail__counts mcp-mono">
          {{ translate('mcp.exposure.counts', { tools: detail.tools, resources: detail.resources, prompts: detail.prompts }) }}
        </p>
      </section>

      <DsAlert
        level="info"
        :title="translate('mcp.exposure.authReminder.title')"
        :description="translate('mcp.exposure.authReminder.description')"
      />

      <section v-for="kind in KINDS" :key="kind" class="mcp-detail__section">
        <h3 class="mcp-detail__heading">
          {{ kindLabel(kind) }} <span class="mcp-muted">({{ entriesOf(detail, kind).length }})</span>
        </h3>
        <p v-if="entriesOf(detail, kind).length === 0" class="mcp-muted">
          {{ translate('mcp.exposure.detail.none') }}
        </p>
        <div v-for="entry in entriesOf(detail, kind)" :key="entry.ref" class="mcp-detail__entry">
          <div class="mcp-detail__entry-head">
            <span class="mcp-mono">{{ entry.name }}</span>
            <DsBadge :label="entry.ref" variant="mono" :truncate="false" />
          </div>
          <p class="mcp-detail__description">{{ entry.description || translate('mcp.noDescription') }}</p>
          <details class="mcp-detail__schema">
            <summary>{{ translate('mcp.exposure.detail.schema') }}</summary>
            <DsCodeBlock :code="schemaText(entry)" language="json" />
          </details>
          <details v-if="Object.keys(entry.output_schema ?? {}).length > 0" class="mcp-detail__schema">
            <summary>{{ translate('mcp.exposure.detail.outputSchema') }}</summary>
            <DsCodeBlock :code="JSON.stringify(entry.output_schema, null, 2)" language="json" />
          </details>
        </div>
      </section>

      <section class="mcp-detail__section">
        <h3 class="mcp-detail__heading">{{ translate('mcp.exposure.detail.clients') }}</h3>
        <p v-if="detail.grants.length === 0" class="mcp-muted">
          {{ translate('mcp.exposure.detail.noClients') }}
        </p>
        <ul v-else class="mcp-detail__list">
          <li v-for="grant in detail.grants" :key="grant.grant_id" class="mcp-detail__grant">
            <span class="mcp-mono">{{ grant.consumer }}</span>
            <span class="mcp-muted">{{ grant.capability }}</span>
            <DsBadge :label="grant.state" variant="neutral" :truncate="false" />
          </li>
        </ul>
        <button type="button" class="mcp-link" @click="emit('navigate', '/permissions')">
          {{ translate('mcp.openPermissions') }}
        </button>
      </section>

      <section class="mcp-detail__section">
        <h3 class="mcp-detail__heading">{{ translate('mcp.exposure.detail.calls') }}</h3>
        <p v-if="detail.recent_calls.length === 0" class="mcp-muted">
          {{ translate('mcp.exposure.detail.noCalls') }}
        </p>
        <ul v-else class="mcp-detail__list">
          <li v-for="call in detail.recent_calls" :key="`${call.timestamp}-${call.object}`" class="mcp-detail__call">
            <span :title="call.timestamp">{{ formatRelativeTime(call.timestamp) }}</span>
            <span class="mcp-mono">{{ call.principal }}</span>
            <span class="mcp-muted">{{ call.object }} → {{ call.result }}</span>
          </li>
        </ul>
      </section>
    </div>
  </DsSidePanel>
</template>

<style scoped>
.mcp-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.mcp-detail__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.mcp-detail__heading {
  margin: 0;
  font-size: var(--orbit-type-heading-sm-size);
  color: var(--orbit-color-text-primary);
}

.mcp-detail__entry {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  padding: var(--orbit-space-2);
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-sm);
}

.mcp-detail__entry-head {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
}

.mcp-detail__description {
  margin: 0;
  color: var(--orbit-color-text-muted);
}

.mcp-detail__counts {
  margin: 0;
  color: var(--orbit-color-text-muted);
}

.mcp-detail__schema summary {
  cursor: pointer;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-caption-size);
}

.mcp-detail__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.mcp-detail__grant,
.mcp-detail__call {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: center;
  flex-wrap: wrap;
  font-size: var(--orbit-type-caption-size);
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
  text-align: left;
}

.mcp-muted {
  color: var(--orbit-color-text-muted);
}
</style>
