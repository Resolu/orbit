<script setup lang="ts">
/**
 * Route detail side panel (ui 09 §3, CUI-903/904/905).
 *
 * Read-only: full + relative path (copy, KV-002), declared request/response
 * schemas collapsed in Code Blocks (only what the plugin declared, CAP-002),
 * provider link, permission cross-link, and the latest aggregated errors with
 * an exploitable summary, a copyable `request_id` and a logs link. The raw
 * exception is only ever inside a collapsed Code Block (ERR-003).
 */
import { computed, ref } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type { FunctionalState } from '@/components/ds/types'
import { useViewport } from '@/composables/useViewport'
import { translate } from '@/i18n'
import type { RouteContract } from '@/services/api-gateway'
import type { ApiErrorRow, ApiRouteRow } from '@/types/api-gateway'
import { maskText } from '@/utils/secrets-masking'

const props = defineProps<{
  open: boolean
  row: ApiRouteRow | null
  contract: RouteContract | null
  errors: readonly ApiErrorRow[]
  loading: boolean
  error: string | null
}>()

const emit = defineEmits<{ close: []; navigate: [path: string] }>()

// ui 09 §9: in compact the detail is an overlay, not a squeezed column.
const viewport = useViewport()
const overlay = computed(() => viewport.regime.value === 'compact')

const uiState = computed<FunctionalState>(() => {
  if (props.row === null) return 'unknown'
  if (props.row.health === 'active') return 'running'
  if (props.row.health === 'error') return 'failed'
  return 'offline'
})

const relatedErrors = computed(() =>
  props.errors.filter((error) => error.pluginId === props.row?.pluginId).slice(0, 3),
)

const expandedErrors = ref<Set<string>>(new Set())

function toggleTechnical(id: string): void {
  const next = new Set(expandedErrors.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedErrors.value = next
}

function codeBlock(value: unknown): string {
  if (value === null || value === undefined) return ''
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return ''
  }
}

const requestCode = computed(() => codeBlock(props.contract?.request ?? null))
const responseCode = computed(() => codeBlock(props.contract?.response ?? null))
</script>

<template>
  <DsSidePanel
    :open="props.open"
    :title="props.row?.fullPath ?? ''"
    :overlay="overlay"
    persist-key="orbit.sidePanel.api.width"
    @close="emit('close')"
  >
    <div v-if="props.row !== null" class="api-detail" :data-route="props.row.key">
      <div v-if="props.loading" class="api-detail__loading" aria-busy="true">
        <DsSkeleton variant="rect" height="var(--orbit-space-6)" />
        <DsSkeleton variant="rect" height="var(--orbit-space-12)" />
      </div>

      <template v-else>
        <section class="api-detail__section">
          <h3 class="api-detail__title">{{ translate('api.detail.paths') }}</h3>
          <div class="api-detail__field">
            <span class="api-detail__label">{{ translate('api.detail.fullPath') }}</span>
            <DsRefDisplay :value="props.row.fullPath" variant="block" />
          </div>
          <div class="api-detail__field">
            <span class="api-detail__label">{{ translate('api.detail.relativePath') }}</span>
            <DsRefDisplay :value="props.row.path" variant="block" />
          </div>
        </section>

        <section class="api-detail__section">
          <h3 class="api-detail__title">{{ translate('api.detail.identity') }}</h3>
          <dl class="api-detail__kv">
            <dt>{{ translate('api.column.method') }}</dt>
            <dd><DsBadge :label="props.row.method" variant="mono" :truncate="false" /></dd>
            <dt>{{ translate('api.column.version') }}</dt>
            <dd>v{{ props.row.major }}<span v-if="props.row.version"> ({{ props.row.version }})</span></dd>
            <dt>{{ translate('api.column.state') }}</dt>
            <dd>
              <DsTooltip :label="props.row.stateLabel">
                <DsStatusIndicator
                  :state="uiState"
                  :object="props.row.pluginId"
                  :label="props.row.health"
                />
              </DsTooltip>
            </dd>
            <dt>{{ translate('api.column.surface') }}</dt>
            <dd><DsRefDisplay :value="props.row.surfaceRef" /></dd>
            <dt>{{ translate('api.column.provider') }}</dt>
            <dd>
              <DsRefDisplay
                :value="props.row.pluginName"
                :link="`/plugins/${encodeURIComponent(props.row.pluginId)}`"
                @navigate="emit('navigate', $event)"
              />
            </dd>
          </dl>
        </section>

        <section class="api-detail__section">
          <h3 class="api-detail__title">{{ translate('api.detail.permission') }}</h3>
          <p class="api-detail__hint">{{ translate('api.detail.permissionHint') }}</p>
          <DsButton variant="secondary" size="sm" @click="emit('navigate', '/permissions?tab=grants')">
            {{ translate('api.detail.openPermissions') }}
          </DsButton>
        </section>

        <section class="api-detail__section">
          <h3 class="api-detail__title">{{ translate('api.detail.contracts') }}</h3>
          <p class="api-detail__hint">{{ translate('api.detail.contractsHint') }}</p>
          <p v-if="props.error !== null" class="api-detail__error">{{ props.error }}</p>
          <details class="api-detail__collapse" data-testid="api-contract-request">
            <summary>{{ translate('api.detail.requestSchema') }}</summary>
            <DsCodeBlock v-if="requestCode" :code="requestCode" language="json" />
            <p v-else class="api-detail__hint">{{ translate('api.detail.noSchema') }}</p>
          </details>
          <details class="api-detail__collapse" data-testid="api-contract-response">
            <summary>{{ translate('api.detail.responseSchema') }}</summary>
            <DsCodeBlock v-if="responseCode" :code="responseCode" language="json" />
            <p v-else class="api-detail__hint">{{ translate('api.detail.noSchema') }}</p>
          </details>
        </section>

        <section class="api-detail__section">
          <h3 class="api-detail__title">{{ translate('api.detail.lastErrors') }}</h3>
          <DsEmptyState
            v-if="relatedErrors.length === 0"
            :title="translate('api.detail.noErrors')"
            icon="api"
          />
          <ul v-else class="api-detail__errors">
            <li v-for="entry in relatedErrors" :key="entry.id" class="api-detail__error-row">
              <div class="api-detail__error-line">
                <DsBadge :label="entry.code" variant="mono" :truncate="false" />
                <span class="api-detail__time">{{ entry.timestamp }}</span>
              </div>
              <p class="api-detail__message">{{ maskText(entry.message) }}</p>
              <div class="api-detail__error-line">
                <span class="api-detail__label">{{ translate('api.errors.requestId') }}</span>
                <DsRefDisplay v-if="entry.requestId" :value="entry.requestId" />
                <span v-else>—</span>
                <DsButton variant="ghost" size="sm" @click="emit('navigate', '/logs')">
                  {{ translate('api.errors.openLogs') }}
                </DsButton>
              </div>
              <button
                v-if="entry.technical"
                type="button"
                class="api-detail__toggle"
                :aria-expanded="expandedErrors.has(entry.id)"
                @click="toggleTechnical(entry.id)"
              >
                {{ translate('api.errors.technical') }}
              </button>
              <DsCodeBlock
                v-if="entry.technical && expandedErrors.has(entry.id)"
                :code="maskText(entry.technical)"
                language="text"
              />
            </li>
          </ul>
        </section>
      </template>
    </div>
  </DsSidePanel>
</template>

<style scoped>
.api-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.api-detail__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.api-detail__title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  text-transform: uppercase;
  color: var(--orbit-color-text-muted);
}

.api-detail__field {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.api-detail__label {
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.api-detail__kv {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: var(--orbit-space-1) var(--orbit-space-3);
  margin: 0;
}

.api-detail__kv dt {
  color: var(--orbit-color-text-muted);
}

.api-detail__kv dd {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-1);
  min-width: 0;
}

.api-detail__hint {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.api-detail__error {
  margin: 0;
  color: var(--orbit-color-feedback-error-text);
  font-size: var(--orbit-type-body-sm-size);
}

.api-detail__collapse {
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
  padding: var(--orbit-space-2);
}

.api-detail__collapse summary {
  cursor: pointer;
  color: var(--orbit-color-text-primary);
}

.api-detail__toggle {
  align-self: flex-start;
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
  text-decoration: underline;
}

.api-detail__errors {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.api-detail__error-row {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  padding: var(--orbit-space-2);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
}

.api-detail__error-line {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.api-detail__time {
  color: var(--orbit-color-text-muted);
  font-variant-numeric: tabular-nums;
  font-size: var(--orbit-type-body-sm-size);
}

.api-detail__message {
  margin: 0;
  overflow-wrap: anywhere;
}

.api-detail__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
</style>
