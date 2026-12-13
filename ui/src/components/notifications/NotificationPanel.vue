<script setup lang="ts">
/**
 * Bell panel (prompt 09-03, ui 13 §2, NOTIF-001..003, CUI-1304/1305).
 *
 * 320 px, level 3 (`z.panel`), grouped by day with relative timestamps.
 * "Mark all read" and "Clear" are header actions; Clear is confirmed
 * (CONFIRM-001) and only empties this local consultation (CUI-1304).
 * Keyboard: arrows move through the entries (A11Y-008), Escape closes.
 */
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import type { ConnectionState, SegmentedOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useNotificationsStore } from '@/stores/notifications'
import type { NotificationDayGroup } from '@/services/notifications'

import NotificationItem from './NotificationItem.vue'

const emit = defineEmits<{
  close: []
  openAll: []
  openNotification: [id: string]
  respond: [requestId: string, actionId: string, decision: 'accepted' | 'rejected']
}>()

const props = withDefaults(defineProps<{ connection?: ConnectionState }>(), {
  connection: 'connected',
})

const store = useNotificationsStore()
const confirmClear = ref(false)
const panel = ref<HTMLElement | null>(null)

const filterOptions = computed<SegmentedOption[]>(() => [
  { value: 'unread', label: translate('notifications.panel.unread') },
  { value: 'all', label: translate('notifications.panel.all') },
])

const filterValue = computed(() => (store.unreadOnly ? 'unread' : 'all'))

function setFilter(value: string): void {
  store.setUnreadOnly(value === 'unread')
}

const groups = computed<NotificationDayGroup[]>(() => store.groupedPanel)

function dayLabel(group: NotificationDayGroup): string {
  const now = new Date()
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  if (group.key === 'all') return ''
  if (Number.isNaN(group.date.getTime())) return translate('notifications.group.unknown')
  if (sameDay(group.date, now)) return translate('notifications.group.today')
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (sameDay(group.date, yesterday)) return translate('notifications.group.yesterday')
  return group.date.toLocaleDateString()
}

function clear(): void {
  store.clearConsultation()
  confirmClear.value = false
}

/** A11Y-008: roving arrow navigation over the entries of the panel. */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  const entries = Array.from(
    panel.value?.querySelectorAll<HTMLElement>('[data-notification-item]') ?? [],
  )
  if (entries.length === 0) return
  event.preventDefault()
  const index = entries.indexOf(document.activeElement as HTMLElement)
  const delta = event.key === 'ArrowDown' ? 1 : -1
  const next = Math.min(entries.length - 1, Math.max(0, (index === -1 ? 0 : index + delta)))
  entries[next]?.focus()
}

function onDocumentPointer(event: MouseEvent): void {
  if (panel.value !== null && !panel.value.contains(event.target as Node)) emit('close')
}

onMounted(() => {
  document.addEventListener('mousedown', onDocumentPointer)
  void nextTick(() => {
    panel.value?.querySelector<HTMLElement>('[data-notification-item]')?.focus()
  })
})
onUnmounted(() => document.removeEventListener('mousedown', onDocumentPointer))
</script>

<template>
  <section
    ref="panel"
    class="notification-panel"
    role="dialog"
    :aria-label="translate('notifications.panel.title')"
    data-testid="notification-panel"
    @keydown="onKeydown"
  >
    <header class="notification-panel__header">
      <h2 class="notification-panel__title">{{ translate('notifications.panel.title') }}</h2>
      <div class="notification-panel__actions">
        <DsButton variant="ghost" size="sm" @click="store.markAllRead()">
          {{ translate('notifications.panel.markAllRead') }}
        </DsButton>
        <DsButton
          variant="ghost"
          size="sm"
          :disabled="store.panelItems.length === 0"
          @click="confirmClear = true"
        >
          {{ translate('notifications.panel.clear') }}
        </DsButton>
      </div>
    </header>

    <DsSegmented
      :model-value="filterValue"
      :options="filterOptions"
      :label="translate('notifications.panel.filter')"
      @update:model-value="setFilter"
    />

    <!-- A lost link freezes the data, it never clears it (CONN-002). -->
    <DsConnectionStatus v-if="props.connection !== 'connected'" :status="props.connection" />

    <DsAlert
      v-if="store.loadError"
      level="error"
      :title="translate('notifications.error.title')"
      :description="store.loadError"
    >
      <template #actions>
        <DsButton variant="secondary" size="sm" @click="store.load()">
          {{ translate('notifications.error.retry') }}
        </DsButton>
      </template>
    </DsAlert>
    <DsAlert
      v-else-if="store.partial"
      level="warning"
      :description="translate('notifications.partial.message')"
    />

    <slot name="target" />

    <div v-if="store.loading" class="notification-panel__loading" aria-busy="true" :aria-label="translate('notifications.loading')">
      <DsSkeleton v-for="index in 4" :key="index" variant="rect" height="var(--orbit-space-12)" />
    </div>

    <div v-else-if="store.isEmpty" class="notification-panel__empty">
      <DsEmptyState
        :title="translate('notifications.empty.title')"
        :description="translate('notifications.empty.description')"
        icon="notifications"
      />
    </div>

    <div v-else class="notification-panel__list">
      <section v-for="group in groups" :key="group.key" class="notification-panel__group">
        <h3 v-if="dayLabel(group)" class="notification-panel__day">{{ dayLabel(group) }}</h3>
        <NotificationItem
          v-for="item in group.items"
          :key="item.id"
          :notification="item"
          :request="store.requests[item.id] ?? null"
          :busy="store.responding[item.id] === true"
          panel
          @open="emit('openNotification', item.id)"
          @respond="(actionId, decision) => emit('respond', item.id, actionId, decision)"
        />
      </section>
    </div>

    <footer class="notification-panel__footer">
      <DsButton variant="secondary" size="sm" @click="emit('openAll')">
        {{ translate('notifications.panel.viewAll') }}
      </DsButton>
    </footer>

    <DsConfirmationDialog
      :open="confirmClear"
      :title="translate('notifications.clear.title')"
      :description="translate('notifications.clear.description')"
      :confirm-label="translate('notifications.clear.confirm')"
      @confirm="clear"
      @cancel="confirmClear = false"
    />
  </section>
</template>

<style scoped>
.notification-panel {
  position: absolute;
  top: calc(var(--orbit-layout-header-height) - var(--orbit-space-2));
  right: var(--orbit-space-4);
  z-index: var(--orbit-z-panel, 200);
  width: var(--orbit-layout-panel-default);
  max-height: min(70vh, 640px);
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-2);
  background-color: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
  box-shadow: var(--orbit-shadow-lg);
  overflow: hidden;
}
.notification-panel__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-2);
}
.notification-panel__title {
  margin: 0;
  font-size: var(--orbit-type-title-sm-size);
}
.notification-panel__actions {
  display: flex;
  gap: var(--orbit-space-1);
}
.notification-panel__loading {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-2);
}
.notification-panel__empty {
  padding: var(--orbit-space-4) var(--orbit-space-2);
}
.notification-panel__list {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.notification-panel__day {
  margin: var(--orbit-space-2) var(--orbit-space-3) var(--orbit-space-1);
  font-size: var(--orbit-type-caption-size);
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--orbit-color-text-muted);
}
.notification-panel__footer {
  display: flex;
  justify-content: center;
  padding-top: var(--orbit-space-1);
}
/* 13 §10: compact = full-screen panel. */
@media (max-width: 1279px) {
  .notification-panel {
    position: fixed;
    inset: var(--orbit-layout-header-height) 0 0 0;
    width: 100%;
    max-height: none;
    border-radius: 0;
  }
}
</style>
