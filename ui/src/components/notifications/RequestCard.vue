<script setup lang="ts">
/**
 * Request Card (prompt 09-03, ui 13 §4, CUI-1301..1313).
 *
 * The same card is used by the centre, the page and the critical modal. It
 * renders the emitter-provided text as plain data (CUI-1302), the optional
 * technical content in a copyable Code Block (13 §4.1), the declared actions
 * and, once answered or expired, the final state with disabled buttons
 * (CUI-1309/CUI-1313). The Core never executes the chosen action (CUI-1308).
 */
import { computed, onUnmounted, ref } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import {
  formatCountdown,
  relativeTime,
  requestStateLabel,
  secondsUntil,
  sourceLabel,
  technicalContent,
} from '@/services/notifications'
import type { ActionRequest, AppNotification, NotificationAction } from '@/types/notifications'

const props = withDefaults(
  defineProps<{
    notification: AppNotification
    request?: ActionRequest | null
    busy?: boolean
    /** Show the full action set even outside the modal. */
    compact?: boolean
  }>(),
  { request: null, busy: false, compact: false },
)
const emit = defineEmits<{
  respond: [actionId: string, decision: 'accepted' | 'rejected']
  openTarget: []
}>()

const now = ref(Date.now())
const timer = setInterval(() => {
  now.value = Date.now()
}, 1000)
onUnmounted(() => clearInterval(timer))

const actions = computed<NotificationAction[]>(() => {
  if (props.notification.actions.length > 0) return props.notification.actions
  const fromRequest = props.request?.notification?.actions ?? []
  return fromRequest
})

const expiresAt = computed(() => props.request?.expires_at ?? props.notification.expires_at)
const remaining = computed(() => secondsUntil(expiresAt.value, now.value))
/** CUI-1313: the countdown is only rendered under one minute. */
const showCountdown = computed(
  () => remaining.value !== null && remaining.value > 0 && remaining.value < 60,
)

const state = computed(() => props.request?.state ?? props.notification.request_state ?? 'pending')
const pending = computed(() => state.value === 'pending')
const expired = computed(() => state.value === 'expired')
const finalLabel = computed(() => {
  const answeredAt = props.request?.answered_at ?? props.notification.answered_at
  const stateText = translate(requestStateLabel(state.value))
  if (answeredAt) {
    return translate('notifications.request.state.final', {
      state: stateText,
      when: relativeTime(answeredAt, now.value),
    })
  }
  return stateText
})

const code = computed(() => technicalContent(props.notification))

function decide(action: NotificationAction): void {
  if (!pending.value || props.busy) return
  emit('respond', action.id, action.style === 'danger' ? 'rejected' : 'accepted')
}
</script>

<template>
  <article
    class="request-card"
    :class="{ 'request-card--expired': expired, 'request-card--compact': props.compact }"
    :data-request-state="state"
    data-testid="request-card"
  >
    <header class="request-card__header">
      <span class="request-card__icon" aria-hidden="true">
        <component :is="icon('notifications')" :size="ICON_SIZES.sm" />
      </span>
      <span class="request-card__source">{{ sourceLabel(props.notification.source) }}</span>
      <DsBadge
        :label="translate(requestStateLabel(state))"
        :variant="expired ? 'neutral' : pending ? 'accent' : 'status'"
      />
    </header>

    <h3 class="request-card__title">{{ props.notification.title }}</h3>
    <!-- CUI-1302: plain text, never v-html. -->
    <p v-if="props.notification.body" class="request-card__body">{{ props.notification.body }}</p>

    <DsCodeBlock v-if="code" :code="code" />

    <div class="request-card__footer">
      <span
        v-if="showCountdown"
        class="request-card__countdown"
        :aria-label="translate('notifications.request.expiresIn', { time: formatCountdown(remaining ?? 0) })"
      >
        {{ translate('notifications.request.expiresIn', { time: formatCountdown(remaining ?? 0) }) }}
      </span>
      <span v-else-if="!pending" class="request-card__final" data-testid="request-final-state">
        {{ finalLabel }}
      </span>
      <span v-else-if="expired" class="request-card__final">
        {{ translate('notifications.request.expired') }}
      </span>

      <div class="request-card__actions">
        <DsButton
          v-if="props.request?.target_valid"
          variant="ghost"
          size="sm"
          @click="emit('openTarget')"
        >
          {{ translate('notifications.page.openTarget') }}
        </DsButton>
        <DsButton
          v-for="action in actions"
          :key="action.id"
          :variant="action.style === 'primary' ? 'primary' : action.style === 'danger' ? 'danger' : 'secondary'"
          size="sm"
          :disabled="!pending || props.busy"
          :loading="props.busy"
          @click="decide(action)"
        >
          {{ action.label }}
        </DsButton>
      </div>
    </div>
  </article>
</template>

<style scoped>
.request-card {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
  background-color: var(--orbit-color-surface-secondary);
}
.request-card--expired {
  opacity: 0.85;
}
.request-card__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}
.request-card__icon {
  display: inline-flex;
  color: var(--orbit-color-text-muted);
}
.request-card__source {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
.request-card__title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  line-height: var(--orbit-type-label-line-height);
  color: var(--orbit-color-text-primary);
  word-break: break-word;
}
.request-card__body {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-secondary);
}
.request-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}
.request-card__countdown {
  font-family: var(--orbit-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--orbit-type-mono-sm-size);
  color: var(--orbit-color-feedback-warning-fg);
}
.request-card__final {
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
.request-card__actions {
  display: flex;
  gap: var(--orbit-space-2);
  margin-left: auto;
  flex-wrap: wrap;
}
@media (max-width: 1279px) {
  .request-card__actions {
    width: 100%;
    flex-direction: column;
    margin-left: 0;
  }
}
</style>
