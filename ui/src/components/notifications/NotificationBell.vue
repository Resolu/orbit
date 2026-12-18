<script setup lang="ts">
/**
 * Bell of the global header + notification panel (prompt 09-03, ui 13 §2,
 * CUI-1303). The badge counts unread notifications only and turns danger when
 * a critical action request is pending; it never renders "0" (13 §9).
 *
 * The component owns the live subscription to `/api/core/events` (injectable
 * for tests), reconciles by GET after every resume (DEC-T13) and resolves a
 * click through the Core-provided navigation registry before navigating
 * (CUI-1317). A target that cannot be reached renders the 13 §8.1 screen while
 * the notification stays readable.
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { createCoreNotificationSource, type NotificationEventSource } from '@/services/notification-events'
import { targetQuery, type TargetResolution } from '@/services/notifications'
import { useNotificationsStore } from '@/stores/notifications'
import { useRouterStore } from '@/stores/router'

import CriticalRequestModal from './CriticalRequestModal.vue'
import NotificationPanel from './NotificationPanel.vue'
import NotificationTargetScreen from './NotificationTargetScreen.vue'

const props = withDefaults(
  defineProps<{ eventSource?: NotificationEventSource | null }>(),
  {},
)

const store = useNotificationsStore()
const router = useRouterStore()
const fallback = ref<TargetResolution | null>(null)

let disconnect: (() => void) | null = null

function createSourceSafely(): NotificationEventSource | null {
  try {
    return createCoreNotificationSource()
  } catch {
    // No WebSocket (tests, embedded host): GET reconciliation still works.
    return null
  }
}

const badgeLabel = computed(() =>
  translate('notifications.panel.badge', { count: store.badgeCount }),
)
const badgeText = computed(() => (store.badgeCount > 99 ? '99+' : String(store.badgeCount)))
const connectionStatus = computed<'connected' | 'reconnecting' | 'disconnected'>(() =>
  store.connection === 'connected'
    ? 'connected'
    : store.connection === 'reconnecting'
      ? 'reconnecting'
      : 'disconnected',
)

function toggle(): void {
  if (store.panelOpen) {
    store.closePanel()
  } else {
    fallback.value = null
    void store.openPanel()
  }
}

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
    store.closePanel()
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

function openAll(): void {
  store.closePanel()
  router.navigate('/notifications')
}

onMounted(() => {
  void store.refreshCounters()
  const source = props.eventSource === undefined ? createSourceSafely() : props.eventSource
  if (source === null) return
  disconnect = source.subscribe((event) => store.applyEvent(event))
  source.onResumeNeeded(() => {
    void store.refreshCounters()
    void store.load()
  })
  source.onStateChange?.((state) => {
    store.setConnection(state === 'open' ? 'connected' : state === 'connecting' ? 'reconnecting' : 'disconnected')
  })
})

onUnmounted(() => {
  disconnect?.()
  disconnect = null
})
</script>

<template>
  <div class="notification-bell-wrapper">
    <button
      type="button"
      class="notification-bell"
      :aria-label="badgeLabel"
      :aria-expanded="store.panelOpen ? 'true' : 'false'"
      aria-haspopup="dialog"
      data-testid="notification-bell"
      @click="toggle"
    >
      <component :is="icon('notifications')" :size="ICON_SIZES.md" aria-hidden="true" />
      <!-- 13 §9: no badge at all when nothing is unread, never "0". -->
      <span
        v-if="store.badgeCount > 0"
        class="notification-bell__badge"
        :class="{ 'notification-bell__badge--danger': store.hasCriticalRequest }"
        data-testid="notification-badge"
      >
        {{ badgeText }}
      </span>
    </button>

    <NotificationPanel
      v-if="store.panelOpen"
      :connection="connectionStatus"
      @close="store.closePanel()"
      @open-all="openAll"
      @open-notification="openNotification"
      @respond="respond"
    >
      <template v-if="fallback" #target>
        <NotificationTargetScreen
          :resolution="fallback"
          @back="fallback = null"
          @resolved="fallback = null"
        />
      </template>
    </NotificationPanel>

    <CriticalRequestModal />
  </div>
</template>

<style scoped>
.notification-bell-wrapper {
  position: relative;
  display: inline-flex;
}
.notification-bell {
  position: relative;
  display: grid;
  place-items: center;
  width: var(--orbit-layout-control-md);
  height: var(--orbit-layout-control-md);
  color: var(--orbit-color-text-secondary);
  background: transparent;
  border: none;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}
.notification-bell:hover {
  color: var(--orbit-color-text-primary);
  background-color: var(--orbit-color-surface-hover);
}
.notification-bell:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-focus);
  outline-offset: var(--orbit-border-width-thick);
}
.notification-bell__badge {
  position: absolute;
  top: 0;
  right: 0;
  min-width: var(--orbit-space-4);
  height: var(--orbit-space-4);
  padding: 0 var(--orbit-space-1);
  display: grid;
  place-items: center;
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-accent-500);
  color: var(--orbit-color-text-on-accent);
  font-size: var(--orbit-type-micro-size, 10px);
  line-height: 1;
  font-variant-numeric: tabular-nums;
}
.notification-bell__badge--danger {
  background-color: var(--orbit-color-action-danger-bg);
}
</style>
