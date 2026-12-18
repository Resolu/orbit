<script setup lang="ts">
/**
 * « Plugins » side panel of `/monitoring` (UI 11 §3.3, 480 px in wide).
 *
 * One line per plugin: canonical Status Indicator + label (arch. 16 §7,
 * CUI-501: a `degraded` health is `running` + a warning badge, never a local
 * tenth state), consecutive-failure counter, effective policy (heartbeat,
 * tolerance, on_failure) and last transition. A plugin whose health read
 * failed keeps its line with the precise error as a tooltip (EMPTY-007) —
 * never an empty row. Click → plugin detail (CUI-106).
 */
import { computed } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { translate } from '@/i18n'
import { policySummary, pluginHealthState, relativeTimestamp } from '@/services/monitoring'
import type { PluginHealthOverview } from '@/types/core-api'

const props = withDefaults(
  defineProps<{
    plugins: PluginHealthOverview[]
    loading: boolean
    error: boolean
    now: number
  }>(),
  {},
)

const emit = defineEmits<{ retry: []; navigate: [pluginId: string] }>()

const ordered = computed(() =>
  [...props.plugins].sort((left, right) => left.plugin_id.localeCompare(right.plugin_id)),
)

function view(item: PluginHealthOverview): ReturnType<typeof pluginHealthState> {
  return pluginHealthState(item)
}

function transition(item: PluginHealthOverview): string {
  return item.last_transition === null ? '—' : relativeTimestamp(item.last_transition, props.now)
}
</script>

<template>
  <div class="plugins-health" data-monitoring-plugins>
    <div v-if="props.loading" class="plugins-health__loading" role="status" aria-live="polite">
      <DsSkeleton v-for="index in 5" :key="index" variant="text" width="100%" />
      <span class="ds-visually-hidden">{{ translate('ds.loading.title') }}</span>
    </div>

    <DsErrorState
      v-else-if="props.error && props.plugins.length === 0"
      :title="translate('monitoring.plugins.error.title')"
      :description="translate('monitoring.plugins.error.description')"
      :retry-label="translate('monitoring.retry')"
      @retry="emit('retry')"
    />

    <DsEmptyState
      v-else-if="props.plugins.length === 0"
      icon="plugins"
      :title="translate('monitoring.plugins.empty.title')"
      :description="translate('monitoring.plugins.empty.description')"
    />

    <ul v-else class="plugins-health__list" role="list">
      <li v-for="item in ordered" :key="item.plugin_id" class="plugins-health__item">
        <button
          type="button"
          class="plugins-health__row"
          :data-plugin-id="item.plugin_id"
          :data-health-status="item.status ?? 'unknown'"
          :data-warning="view(item).warning ? 'true' : 'false'"
          @click="emit('navigate', item.plugin_id)"
        >
          <span class="plugins-health__head">
            <DsStatusIndicator
              :state="view(item).state"
              :object="item.plugin_id"
            />
            <DsBadge
              v-if="view(item).warning"
              variant="status"
              state="running"
              :label="translate('monitoring.plugins.degradedBadge')"
            />
            <DsBadge
              v-if="item.status === 'failed'"
              variant="status"
              state="failed"
              :label="translate('monitoring.plugins.failedBadge')"
            />
            <span class="plugins-health__plugin">{{ item.plugin_id }}</span>
          </span>

          <span v-if="item.error !== null" class="plugins-health__line">
            <DsTooltip :label="item.error">
              <span class="plugins-health__error" tabindex="0" :aria-label="item.error">
                {{ translate('monitoring.plugins.unreachable') }}
              </span>
            </DsTooltip>
          </span>

          <template v-else>
            <span class="plugins-health__line">
              <span class="plugins-health__meta">
                {{ translate('monitoring.plugins.failures', { count: item.consecutive_failures }) }}
              </span>
              <span class="plugins-health__meta plugins-health__policy">
                {{ policySummary(item) }}
              </span>
            </span>
            <span class="plugins-health__line plugins-health__transition">
              {{ translate('monitoring.plugins.lastTransition', { when: transition(item) }) }}
            </span>
            <span v-if="item.cause" class="plugins-health__cause" :title="item.cause">
              {{ item.cause }}
            </span>
          </template>
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.plugins-health {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.plugins-health__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.plugins-health__list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.plugins-health__row {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  width: 100%;
  padding: var(--orbit-space-2);
  text-align: left;
  background: transparent;
  border: var(--orbit-border-width-hairline) solid transparent;
  border-radius: var(--orbit-radius-md);
  color: inherit;
  cursor: pointer;
}

.plugins-health__row:hover {
  background-color: var(--orbit-color-surface-hover);
}

.plugins-health__row:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.plugins-health__head {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.plugins-health__plugin {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
  color: var(--orbit-color-text-primary);
}

.plugins-health__line {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.plugins-health__meta {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}

.plugins-health__policy {
  font-family: var(--orbit-font-mono);
}

.plugins-health__transition {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}

.plugins-health__cause {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-secondary);
}

.plugins-health__error {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-feedback-warning-fg);
  cursor: help;
}
</style>
