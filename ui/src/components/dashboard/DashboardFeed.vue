<script setup lang="ts">
/**
 * Activity Feed — main content zone (FEED-001..003, STREAM-001).
 *
 * Newest-first chronological stream of the events received over the
 * `/api/core/events` WebSocket. Item = source (icon 20 px + Core/plugin) +
 * event text + relative timestamp (TIME-002, absolute in tooltip, TIME-003).
 * Only the newly inserted item animates (FEED-002, ANIM-011 `ds-slide-in`);
 * clicking an entity navigates (CUI-106). States (FEED-003): skeletons,
 * empty (CUI-001 action when no plugin is installed), error + retry.
 */
import { computed } from 'vue'

import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { useReducedMotion } from '@/composables/useReducedMotion'
import { formatAbsoluteTooltip, formatRelativeTime } from '@/utils/time'
import type { DashboardFeedItem } from '@/services/dashboard-data'

const props = withDefaults(
  defineProps<{
    items: DashboardFeedItem[]
    loading: boolean
    error: boolean
    zeroPlugins: boolean
    enteringIds?: ReadonlySet<string>
  }>(),
  { enteringIds: () => new Set<string>() },
)

const emit = defineEmits<{ activate: [item: DashboardFeedItem]; retry: []; install: [] }>()

const reducedMotion = useReducedMotion()

const FEED_SKELETON_COUNT = 5

/** FEED-001: text is composed from externalised keys (I18N-003). */
function itemText(item: DashboardFeedItem): string {
  return translate(item.textKey, item.textParams)
}

const emptyTitle = computed(() =>
  props.zeroPlugins
    ? translate('dashboard.feed.empty.title')
    : translate('dashboard.feed.empty.neutral.title'),
)
const emptyDescription = computed(() =>
  props.zeroPlugins
    ? translate('dashboard.feed.empty.description')
    : translate('dashboard.feed.empty.neutral.description'),
)
</script>

<template>
  <section
    class="dash-feed"
    :aria-label="translate('dashboard.feed.label')"
    :aria-busy="props.loading ? 'true' : undefined"
  >
    <div class="dash-feed__header">
      <h2 class="dash-feed__title">{{ translate('dashboard.feed.title') }}</h2>
      <!-- A11Y-011: the pulse alternative is a static label under reduced motion. -->
      <span v-if="!reducedMotion" class="dash-feed__live" data-feed-live>
        <span class="dash-feed__live-dot" aria-hidden="true" />
        {{ translate('dashboard.feed.live') }}
      </span>
      <span v-else class="dash-feed__live" data-feed-live>
        {{ translate('dashboard.feed.live') }}
      </span>
    </div>

    <!-- A11Y: new events are announced without stealing focus (FEED/EMPTY-003). -->
    <p class="ds-visually-hidden" role="status" aria-live="polite" data-feed-live-region>
      <span v-if="props.items.length > 0 && !props.loading">
        {{ itemText(props.items[0]!) }}
      </span>
    </p>

    <!-- EMPTY-002: skeletons with the exact final geometry. -->
    <ol v-if="props.loading" class="dash-feed__list" aria-hidden="true">
      <li v-for="index in FEED_SKELETON_COUNT" :key="index" class="dash-feed__item">
        <DsSkeleton variant="circle" width="20px" />
        <span class="dash-feed__body">
          <DsSkeleton variant="text" width="70%" />
          <DsSkeleton variant="text" width="30%" />
        </span>
      </li>
    </ol>

    <!-- ERR-002: zone-level error with a retry action; data stays visible. -->
    <DsErrorState
      v-else-if="props.error"
      :title="translate('dashboard.feed.error.title')"
      :description="translate('dashboard.feed.error.description')"
      :retry-label="translate('ds.common.retry')"
      @retry="emit('retry')"
    />

    <DsEmptyState
      v-else-if="props.items.length === 0"
      icon="plugins"
      :title="emptyTitle"
      :description="emptyDescription"
      :action-label="props.zeroPlugins ? translate('dashboard.feed.empty.action') : ''"
      primary-action
      @action="emit('install')"
    />

    <ol v-else class="dash-feed__list">
      <li
        v-for="item in props.items"
        :key="item.id"
        class="dash-feed__item"
        :class="{ 'dash-feed__item--enter': props.enteringIds.has(item.id) }"
        :data-seq="item.seq"
      >
        <button
          type="button"
          class="dash-feed__row"
          :data-link="item.link ?? ''"
          :aria-label="`${translate(item.sourceLabelKey)} ${item.sourceName}: ${itemText(item)}`"
          @click="item.link !== null && emit('activate', item)"
        >
          <span class="dash-feed__source" aria-hidden="true">
            <component :is="icon(item.icon)" :size="ICON_SIZES.md" />
          </span>
          <span class="dash-feed__body">
            <span class="dash-feed__text">
              <span class="dash-feed__source-name">{{ item.sourceName }}</span>
              {{ itemText(item) }}
            </span>
            <span class="dash-feed__time" :title="formatAbsoluteTooltip(item.time)">
              {{ formatRelativeTime(item.time, Date.now()) }}
            </span>
          </span>
        </button>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.dash-feed {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  min-height: 0;
}

.dash-feed__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.dash-feed__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
  font-weight: var(--orbit-type-title-md-weight);
  line-height: var(--orbit-type-title-md-line-height);
}

.dash-feed__live {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-state-running-text);
}

.dash-feed__live-dot {
  width: 8px;
  height: 8px;
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-state-running-dot);
  animation: ds-state-pulse 2s var(--orbit-animation-easing-linear) infinite;
}

.dash-feed__list {
  margin: 0;
  padding: 0;
  list-style: none;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-lg);
  background-color: var(--orbit-color-surface-primary);
  overflow: auto;
}

.dash-feed__item {
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.dash-feed__item:last-child {
  border-bottom: none;
}

/* FEED-002 / ANIM-011: the standard slide-in (fade + 4 px) runs only on the
   newly inserted element; existing items are keyed and never re-mounted. */
.dash-feed__item--enter {
  animation: ds-slide-in var(--orbit-animation-duration-base) var(--orbit-animation-easing-entry);
}

.dash-feed__row {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-3);
  width: 100%;
  padding: var(--orbit-space-2) var(--orbit-space-4);
  background: none;
  border: none;
  text-align: left;
  font: inherit;
  color: inherit;
  cursor: pointer;
}

.dash-feed__row:hover {
  background-color: var(--orbit-color-surface-hover);
}

.dash-feed__row:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: -2px;
}

.dash-feed__source {
  display: inline-flex;
  color: var(--orbit-color-text-secondary);
}

.dash-feed__body {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-half);
  min-width: 0;
}

.dash-feed__text {
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
  color: var(--orbit-color-text-primary);
}

.dash-feed__source-name {
  color: var(--orbit-color-text-link);
}

.dash-feed__time {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
</style>
