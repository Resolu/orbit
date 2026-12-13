<script setup lang="ts">
/**
 * One entry of the notification centre (NOTIF-001..003, CUI-1301/1302).
 *
 * Unread = accent tint + dot, read = primary surface. The title/body are
 * rendered as text only. An interactive request embeds the shared Request
 * Card; the entry itself stays a plain button so actions are never nested
 * inside another interactive element.
 */
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, iconNameFromName, type IconName } from '@/icons/registry'
import { notificationIcon, relativeTime, sourceLabel, sourcePluginId } from '@/services/notifications'
import { useNavigationStore } from '@/stores/navigation'
import { useNotificationsStore } from '@/stores/notifications'
import type { ActionRequest, AppNotification } from '@/types/notifications'

import RequestCard from './RequestCard.vue'

const props = withDefaults(
  defineProps<{
    notification: AppNotification
    request?: ActionRequest | null
    busy?: boolean
    /** Compact panel entry hides the full request actions behind the modal. */
    panel?: boolean
  }>(),
  { request: null, busy: false, panel: false },
)
const emit = defineEmits<{
  open: []
  respond: [actionId: string, decision: 'accepted' | 'rejected']
  openTarget: []
}>()

const store = useNotificationsStore()
const navigation = useNavigationStore()
const interactive = computed(() => props.notification.category === 'interactive')
const unread = computed(() => !props.notification.read)
const time = computed(() =>
  store.preferences.notificationsRelativeTime
    ? relativeTime(props.notification.created_at)
    : new Date(props.notification.created_at).toLocaleString(),
)
const source = computed(() => sourceLabel(props.notification.source))
/** CUI-1301: the emitter's icon when registered, the category glyph otherwise. */
const glyph = computed<IconName>(() => {
  const pluginId = sourcePluginId(props.notification.source)
  const view = pluginId === null
    ? undefined
    : navigation.views.find((entry) => entry.pluginId === pluginId)
  if (view?.icon) return iconNameFromName(view.icon)
  return notificationIcon(props.notification) as IconName
})
</script>

<template>
  <article
    class="notification-item"
    :class="{ 'notification-item--unread': unread }"
    :data-notification-id="props.notification.id"
    :data-read="unread ? 'false' : 'true'"
  >
    <button
      type="button"
      class="notification-item__main"
      data-notification-item
      @click="emit('open')"
    >
      <span v-if="unread" class="notification-item__dot" aria-hidden="true" />
      <span class="notification-item__icon" aria-hidden="true">
        <component :is="icon(glyph)" :size="ICON_SIZES.sm" />
      </span>
      <span class="notification-item__content">
        <span class="notification-item__meta">
          <span class="notification-item__source">{{ source }}</span>
          <span class="notification-item__time">{{ time }}</span>
        </span>
        <span class="notification-item__title">{{ props.notification.title }}</span>
        <span v-if="props.notification.body" class="notification-item__body">
          {{ props.notification.body }}
        </span>
      </span>
      <span v-if="unread" class="sr-only">{{ translate('notifications.panel.unread') }}</span>
    </button>

    <RequestCard
      v-if="interactive && !props.panel"
      :notification="props.notification"
      :request="props.request"
      :busy="props.busy"
      compact
      @respond="(actionId, decision) => emit('respond', actionId, decision)"
      @open-target="emit('openTarget')"
    />
  </article>
</template>

<style scoped>
.notification-item {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  background-color: var(--orbit-color-surface-primary);
}
.notification-item--unread {
  background-color: var(--orbit-color-accent-tint);
}
.notification-item__main {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-3);
  min-height: var(--orbit-space-16);
  padding: var(--orbit-space-3);
  width: 100%;
  text-align: left;
  background: transparent;
  border: none;
  color: inherit;
  cursor: pointer;
}
.notification-item__main:hover {
  background-color: var(--orbit-color-surface-hover);
}
.notification-item__main:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-focus);
  outline-offset: calc(-1 * var(--orbit-border-width-thick));
}
.notification-item__dot {
  width: var(--orbit-space-2);
  height: var(--orbit-space-2);
  margin-top: var(--orbit-space-1);
  border-radius: 50%;
  background-color: var(--orbit-color-accent-500);
  flex: none;
}
.notification-item__icon {
  display: inline-flex;
  color: var(--orbit-color-text-muted);
}
.notification-item__content {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  min-width: 0;
  flex: 1;
}
.notification-item__meta {
  display: flex;
  gap: var(--orbit-space-2);
  justify-content: space-between;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
.notification-item__source {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.notification-item__time {
  flex: none;
  font-variant-numeric: tabular-nums;
}
.notification-item__title {
  font-size: var(--orbit-type-label-size);
  line-height: var(--orbit-type-label-line-height);
  color: var(--orbit-color-text-primary);
  word-break: break-word;
}
.notification-item__body {
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
</style>
