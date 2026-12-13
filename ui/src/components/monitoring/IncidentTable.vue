<script setup lang="ts">
/**
 * Incident table of `/monitoring` (UI 11 §3.2, CUI-1101).
 *
 * Primary columns: relative timestamp (TIME-002), source (link), incident
 * type badge. Secondary: summarised cause (ERR-002), action taken, result.
 * Rows are newest-first (the controller sorts), keyboard reachable (V-27)
 * and virtualised above 200 rows (V-22, DATA-001). Only the rows inserted by
 * the latest real-time batch carry the enter animation (FEED-002,
 * ANIM-011).
 */
import { computed, ref } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import { useScrollViewport } from '@/composables/useScrollViewport'
import { useVirtualList } from '@/composables/useVirtualList'
import { translate } from '@/i18n'
import type { IncidentView } from '@/services/monitoring'

import IncidentDetail from './IncidentDetail.vue'

const props = withDefaults(
  defineProps<{
    incidents: IncidentView[]
    loading: boolean
    error: boolean
    enteringIds: ReadonlySet<string>
    selectedId: string | null
    reactivating?: string | null
    reactivateFailed?: string | null
  }>(),
  { reactivating: null, reactivateFailed: null },
)

const emit = defineEmits<{
  retry: []
  toggle: [id: string]
  viewPlugin: [pluginId: string]
  viewLogs: [pluginId: string]
  reactivate: [pluginId: string]
  adjustPolicy: [pluginId: string]
}>()

const viewport = ref<HTMLElement | null>(null)
const { scrollTop, viewportHeight, onScroll } = useScrollViewport(viewport, 480)
/** Fixed row height: virtualisation is only active while no detail is expanded. */
const ROW_HEIGHT = 56
const virtual = useVirtualList({
  itemCount: computed(() => props.incidents.length),
  rowHeight: ref(ROW_HEIGHT),
  viewportHeight,
  scrollTop,
  threshold: 200,
  enabled: computed(() => props.selectedId === null),
})

const visible = computed(() =>
  props.incidents
    .slice(virtual.start.value, virtual.end.value)
    .map((incident, index) => ({ incident, index: virtual.start.value + index })),
)

const selected = computed(
  () => props.incidents.find((incident) => incident.id === props.selectedId) ?? null,
)
</script>

<template>
  <section class="incidents" :aria-label="translate('monitoring.incidents.label')">
    <div v-if="props.loading" class="incidents__loading" role="status" aria-live="polite">
      <DsSkeleton v-for="index in 5" :key="index" variant="text" width="100%" />
      <span class="ds-visually-hidden">{{ translate('ds.loading.title') }}</span>
    </div>

    <DsErrorState
      v-else-if="props.error && props.incidents.length === 0"
      :title="translate('monitoring.incidents.error.title')"
      :description="translate('monitoring.incidents.error.description')"
      :retry-label="translate('monitoring.retry')"
      @retry="emit('retry')"
    />

    <DsEmptyState
      v-else-if="props.incidents.length === 0"
      icon="stateCompleted"
      :title="translate('monitoring.incidents.empty.title')"
      :description="translate('monitoring.incidents.empty.description')"
    />

    <template v-else>
      <div ref="viewport" class="incidents__viewport" @scroll="onScroll">
        <table class="incidents__table" :aria-rowcount="props.incidents.length">
          <thead>
            <tr>
              <th scope="col">{{ translate('monitoring.column.time') }}</th>
              <th scope="col">{{ translate('monitoring.column.source') }}</th>
              <th scope="col">{{ translate('monitoring.column.type') }}</th>
              <th scope="col" class="incidents__secondary">
                {{ translate('monitoring.column.cause') }}
              </th>
              <th scope="col" class="incidents__secondary">
                {{ translate('monitoring.column.action') }}
              </th>
              <th scope="col" class="incidents__secondary">
                {{ translate('monitoring.column.result') }}
              </th>
              <th scope="col"><span class="ds-visually-hidden">{{ translate('monitoring.column.actions') }}</span></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="virtual.active.value" aria-hidden="true">
              <td :colspan="7" :style="{ height: `${virtual.offsetY.value}px`, padding: 0 }" />
            </tr>
            <template v-for="{ incident, index } in visible" :key="incident.id">
              <tr
                class="incidents__row"
                :class="{ 'incidents__row--enter': props.enteringIds.has(incident.id) }"
                :data-incident-id="incident.id"
                :data-entering="props.enteringIds.has(incident.id) ? 'true' : 'false'"
                :data-severity="incident.severityState"
                :data-row-index="index"
              >
                <td class="incidents__time" :title="incident.absoluteTime">
                  <time :datetime="incident.timestamp">{{ incident.relativeTime }}</time>
                </td>
                <td>
                  <button
                    v-if="incident.pluginLink !== null"
                    type="button"
                    class="incidents__link"
                    @click="emit('viewPlugin', incident.source)"
                  >
                    {{ incident.source }}
                  </button>
                  <span v-else class="incidents__core">{{ incident.source }}</span>
                </td>
                <td>
                  <DsBadge
                    variant="status"
                    :state="incident.severityState"
                    :label="translate(incident.kindLabelKey)"
                    :truncate="false"
                  />
                </td>
                <td class="incidents__secondary incidents__cause" :title="incident.cause">
                  {{ incident.cause }}
                </td>
                <td class="incidents__secondary">
                  {{ translate(incident.actionLabelKey) }}
                </td>
                <td class="incidents__secondary incidents__result" :title="incident.result ?? ''">
                  {{ incident.result ?? '—' }}
                </td>
                <td class="incidents__actions">
                  <DsButton
                    variant="ghost"
                    size="sm"
                    :aria-expanded="props.selectedId === incident.id ? 'true' : 'false'"
                    :aria-controls="`incident-detail-${incident.id}`"
                    @click="emit('toggle', incident.id)"
                  >
                    {{
                      props.selectedId === incident.id
                        ? translate('monitoring.row.collapse')
                        : translate('monitoring.row.expand')
                    }}
                  </DsButton>
                </td>
              </tr>
            </template>
            <tr v-if="virtual.active.value" aria-hidden="true">
              <td
                :colspan="7"
                :style="{
                  height: `${virtual.totalHeight.value - virtual.offsetY.value - (virtual.end.value - virtual.start.value) * ROW_HEIGHT}px`,
                  padding: 0,
                }"
              />
            </tr>
          </tbody>
        </table>
      </div>

      <IncidentDetail
        v-if="selected !== null"
        :incident="selected"
        :reactivating="props.reactivating === selected.source"
        :reactivate-failed="props.reactivateFailed === selected.source"
        @close="emit('toggle', selected.id)"
        @view-plugin="emit('viewPlugin', $event)"
        @view-logs="emit('viewLogs', $event)"
        @reactivate="emit('reactivate', $event)"
        @adjust-policy="emit('adjustPolicy', $event)"
      />
    </template>
  </section>
</template>

<style scoped>
.incidents {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  min-width: 0;
}

.incidents__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.incidents__viewport {
  max-height: calc(var(--orbit-space-16) * 8);
  overflow: auto;
}

.incidents__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--orbit-type-body-sm-size);
}

.incidents__table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: var(--orbit-space-2);
  text-align: left;
  font-size: var(--orbit-type-caption-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-secondary);
  background-color: var(--orbit-color-surface-primary);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.incidents__table td {
  padding: var(--orbit-space-2);
  vertical-align: middle;
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.incidents__time {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  font-variant-numeric: tabular-nums; /* TYPO-008 */
  white-space: nowrap;
}

.incidents__link {
  padding: 0;
  border: none;
  background: none;
  font: inherit;
  color: var(--orbit-color-text-link);
  cursor: pointer;
}

.incidents__link:hover {
  text-decoration: underline;
}

.incidents__link:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.incidents__core {
  color: var(--orbit-color-text-secondary);
}

.incidents__secondary {
  color: var(--orbit-color-text-secondary);
}

.incidents__cause,
.incidents__result {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.incidents__actions {
  text-align: right;
  white-space: nowrap;
}

/* ANIM-011 / FEED-002: the single new row animates, never the whole table. */
.incidents__row--enter {
  animation: ds-slide-in var(--orbit-animation-duration-base) var(--orbit-animation-easing-entry);
}

/* Compact: secondary columns give way to the primary ones (TABLE-002, DASH-001). */
@media (max-width: 1279px) {
  .incidents__secondary {
    display: none;
  }
}
</style>
