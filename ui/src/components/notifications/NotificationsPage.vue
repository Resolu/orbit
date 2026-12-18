<script setup lang="ts">
/**
 * /notifications page (prompt 09-03, ui 13 §2/§7, CUI-1305/1316/1317).
 *
 * Full paginated history with category/level/priority/source/request-state
 * filters, day grouping, search (CUI-307) and the request-history export
 * (CUI-1316). A click resolves its target through the Core registry; an
 * unreachable target renders the 13 §8.1 replacement screen and the
 * notification stays readable.
 */
import { computed, onMounted, ref, watch } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { targetQuery, type NotificationDayGroup, type TargetResolution } from '@/services/notifications'
import { useNotificationsStore } from '@/stores/notifications'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'

import NotificationItem from './NotificationItem.vue'
import NotificationTargetScreen from './NotificationTargetScreen.vue'

const store = useNotificationsStore()
const router = useRouterStore()
const toasts = useToastStore()

const fallback = ref<TargetResolution | null>(null)

const all = translate('notifications.page.filter.all')
const categoryOptions = computed<SelectOption[]>(() => [
  { value: '', label: all },
  { value: 'informative', label: translate('notifications.category.informative') },
  { value: 'interactive', label: translate('notifications.category.interactive') },
])
const levelOptions = computed<SelectOption[]>(() => [
  { value: '', label: all },
  { value: 'info', label: translate('notifications.level.info') },
  { value: 'success', label: translate('notifications.level.success') },
  { value: 'warning', label: translate('notifications.level.warning') },
  { value: 'error', label: translate('notifications.level.error') },
])
const priorityOptions = computed<SelectOption[]>(() => [
  { value: '', label: all },
  { value: 'low', label: translate('notifications.priority.low') },
  { value: 'normal', label: translate('notifications.priority.normal') },
  { value: 'critical', label: translate('notifications.priority.critical') },
])
const requestStateOptions = computed<SelectOption[]>(() => [
  { value: '', label: all },
  { value: 'pending', label: translate('notifications.request.state.pending') },
  { value: 'accepted', label: translate('notifications.request.state.accepted') },
  { value: 'rejected', label: translate('notifications.request.state.rejected') },
  { value: 'expired', label: translate('notifications.request.state.expired') },
  { value: 'cancelled', label: translate('notifications.request.state.cancelled') },
])
const sourceOptions = computed<SelectOption[]>(() => [
  { value: '', label: all },
  ...store.sources.map((source) => ({ value: source, label: source })),
])

const groups = computed<NotificationDayGroup[]>(() => store.groupedPage)

function dayLabel(group: NotificationDayGroup): string {
  if (group.key === 'all') return ''
  if (Number.isNaN(group.date.getTime())) return translate('notifications.group.unknown')
  const now = new Date()
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
  if (sameDay(group.date, now)) return translate('notifications.group.today')
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (sameDay(group.date, yesterday)) return translate('notifications.group.yesterday')
  return group.date.toLocaleDateString()
}

async function applyFilter(): Promise<void> {
  await store.load()
}

watch(
  () => [
    store.filters.category,
    store.filters.level,
    store.filters.priority,
    store.filters.source,
    store.filters.requestState,
  ],
  () => void applyFilter(),
)

async function openNotification(id: string): Promise<void> {
  const notification = store.items.find((item) => item.id === id)
  if (notification === undefined) return
  await store.markRead(id)
  const resolution =
    notification.category === 'interactive'
      ? await store.resolveRequestTarget(id)
      : store.resolveNotificationTarget(notification)
  if (resolution === null) return
  if (resolution.status === 'ok') {
    fallback.value = null
    router.navigate(`${resolution.route}${targetQuery(resolution.reference.params)}`)
  } else {
    fallback.value = resolution
  }
}

function respond(
  requestId: string,
  actionId: string,
  decision: 'accepted' | 'rejected',
): void {
  void store.respond(requestId, actionId, decision)
}

function download(csv: string): void {
  if (typeof document === 'undefined' || typeof URL.createObjectURL !== 'function') return
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `orbit-requests-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

async function exportRequests(): Promise<void> {
  try {
    const csv = await store.exportRequests()
    download(csv)
    toasts.show({
      level: 'success',
      title: translate('notifications.page.export'),
      message: translate('notifications.page.export.done'),
    })
  } catch {
    toasts.show({
      level: 'error',
      title: translate('notifications.page.export'),
      message: translate('notifications.page.export.error'),
    })
  }
}

onMounted(() => {
  void store.load()
  void store.loadRequests()
})
</script>

<template>
  <section class="notifications-page" data-page="notifications">
    <header class="notifications-page__header">
      <div>
        <h1 class="notifications-page__title">{{ translate('notifications.page.title') }}</h1>
        <p class="notifications-page__description">
          {{ translate('notifications.page.description') }}
        </p>
      </div>
      <DsButton variant="secondary" :loading="store.exporting" @click="exportRequests">
        {{ store.exporting ? translate('notifications.page.exporting') : translate('notifications.page.export') }}
      </DsButton>
    </header>

    <div class="notifications-page__filters">
      <DsSearchInput
        :model-value="store.filters.query"
        :label="translate('notifications.page.search.label')"
        :placeholder="translate('notifications.page.search.placeholder')"
        @update:model-value="store.setFilters({ query: $event })"
      />
      <DsSelect
        :model-value="store.filters.category"
        :label="translate('notifications.page.filter.category')"
        :options="categoryOptions"
        size="sm"
        @update:model-value="store.setFilters({ category: $event })"
      />
      <DsSelect
        :model-value="store.filters.level"
        :label="translate('notifications.page.filter.level')"
        :options="levelOptions"
        size="sm"
        @update:model-value="store.setFilters({ level: $event })"
      />
      <DsSelect
        :model-value="store.filters.priority"
        :label="translate('notifications.page.filter.priority')"
        :options="priorityOptions"
        size="sm"
        @update:model-value="store.setFilters({ priority: $event })"
      />
      <DsSelect
        :model-value="store.filters.source"
        :label="translate('notifications.page.filter.source')"
        :options="sourceOptions"
        size="sm"
        @update:model-value="store.setFilters({ source: $event })"
      />
      <DsSelect
        :model-value="store.filters.requestState"
        :label="translate('notifications.page.filter.requestState')"
        :options="requestStateOptions"
        size="sm"
        @update:model-value="store.setFilters({ requestState: $event })"
      />
    </div>

    <DsAlert
      v-if="store.loadError && store.items.length > 0"
      level="error"
      :title="translate('notifications.error.title')"
      :description="store.loadError"
    />
    <DsAlert
      v-else-if="store.partial"
      level="warning"
      :description="translate('notifications.partial.message')"
    />

    <NotificationTargetScreen
      v-if="fallback"
      :resolution="fallback"
      @back="fallback = null"
      @resolved="fallback = null; void store.load()"
    />

    <div v-if="store.loading" class="notifications-page__loading" aria-busy="true">
      <DsSkeleton v-for="index in 5" :key="index" variant="rect" height="var(--orbit-space-12)" />
    </div>

    <DsErrorState
      v-else-if="store.loadError && store.items.length === 0"
      :title="translate('notifications.error.title')"
      :description="store.loadError"
      :retry-label="translate('notifications.error.retry')"
      @retry="store.load()"
    />

    <DsEmptyState
      v-else-if="store.isEmpty"
      :title="translate('notifications.empty.title')"
      :description="translate('notifications.empty.description')"
      icon="notifications"
    />

    <template v-else>
      <section v-for="group in groups" :key="group.key" class="notifications-page__group">
        <h2 v-if="dayLabel(group)" class="notifications-page__day">{{ dayLabel(group) }}</h2>
        <NotificationItem
          v-for="item in group.items"
          :key="item.id"
          :notification="item"
          :request="store.requests[item.id] ?? null"
          :busy="store.responding[item.id] === true"
          @open="openNotification(item.id)"
          @respond="(actionId, decision) => respond(item.id, actionId, decision)"
        />
      </section>

      <div class="notifications-page__more">
        <DsButton
          v-if="store.nextCursor"
          variant="secondary"
          :loading="store.loadingMore"
          @click="store.load(false)"
        >
          {{ translate('notifications.page.loadMore') }}
        </DsButton>
        <span v-else class="notifications-page__end">
          {{ translate('notifications.page.noMore') }}
        </span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.notifications-page {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.notifications-page__header {
  display: flex;
  justify-content: space-between;
  gap: var(--orbit-space-4);
  align-items: flex-start;
  flex-wrap: wrap;
}
.notifications-page__title {
  margin: 0;
  font-size: var(--orbit-type-title-size);
  line-height: var(--orbit-type-title-line-height);
  color: var(--orbit-color-text-primary);
}
.notifications-page__description {
  margin: var(--orbit-space-1) 0 0;
  color: var(--orbit-color-text-muted);
}
.notifications-page__filters {
  display: flex;
  gap: var(--orbit-space-3);
  flex-wrap: wrap;
  align-items: flex-end;
}
.notifications-page__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.notifications-page__day {
  margin: var(--orbit-space-2) 0;
  font-size: var(--orbit-type-caption-size);
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--orbit-color-text-muted);
}
.notifications-page__more {
  display: flex;
  justify-content: center;
  padding: var(--orbit-space-3);
}
.notifications-page__end {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
</style>
