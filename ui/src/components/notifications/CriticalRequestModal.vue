<script setup lang="ts">
/**
 * Critical request modal (prompt 09-03, UI-DEC-P05, ui 13 §4.2, CUI-1314).
 *
 * Level 4 (CONFIRM-003): overlay, focus trap, initial focus on the safe
 * "Decide later" action. `Escape` defers, it never answers. Deferring leaves
 * the request `pending` in the centre (no silent dismissal). The modal is
 * configurable in Settings, but disabling it is never silent: the setting
 * displays the replacement behaviour (persistent badge + inline banner).
 */
import { computed, nextTick, ref, watch } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'
import { useNotificationsStore } from '@/stores/notifications'

import RequestCard from './RequestCard.vue'

const store = useNotificationsStore()
const dialog = ref<HTMLElement | null>(null)
const laterButton = ref<InstanceType<typeof DsButton> | null>(null)
let previousFocus: HTMLElement | null = null

const notification = computed(() => store.currentCritical)
const request = computed(() => store.currentCriticalRequest)
const open = computed(
  () => notification.value !== null && store.preferences.criticalRequestModal,
)

watch(
  open,
  (isOpen) => {
    if (isOpen) {
      previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      void nextTick(() => laterButton.value?.$el?.focus())
    } else if (previousFocus !== null) {
      previousFocus.focus()
      previousFocus = null
    }
  },
  { immediate: true },
)

function later(): void {
  store.decideLater()
}

/** CONFIRM-003: focus trap; Escape = explicit deferral, never an answer. */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    later()
    return
  }
  if (event.key !== 'Tab') return
  const focusables = dialog.value?.querySelectorAll<HTMLElement>(
    'button:not(:disabled), [href], input:not(:disabled), [tabindex]:not([tabindex="-1"])',
  )
  if (!focusables || focusables.length === 0) {
    event.preventDefault()
    return
  }
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const active = document.activeElement
  if (!event.shiftKey && active === last) {
    event.preventDefault()
    first?.focus()
  } else if (event.shiftKey && (active === first || active === dialog.value)) {
    event.preventDefault()
    last?.focus()
  }
}

function respond(actionId: string, decision: 'accepted' | 'rejected'): void {
  const current = notification.value
  if (current === null) return
  void store.respond(current.id, actionId, decision)
}
</script>

<template>
  <div
    v-if="open && notification"
    class="critical-modal"
    data-testid="critical-request-modal"
    @keydown="onKeydown"
  >
    <div class="critical-modal__overlay" aria-hidden="true" />
    <div
      ref="dialog"
      class="critical-modal__dialog"
      role="dialog"
      aria-modal="true"
      :aria-label="translate('notifications.request.critical.title')"
    >
      <header class="critical-modal__header">
        <h2 class="critical-modal__title">
          {{ translate('notifications.request.critical.title') }}
        </h2>
        <p class="critical-modal__description">
          {{ translate('notifications.request.critical.description') }}
        </p>
      </header>

      <RequestCard
        :notification="notification"
        :request="request"
        :busy="store.responding[notification.id] === true"
        @respond="respond"
      />

      <footer class="critical-modal__footer">
        <DsButton ref="laterButton" variant="secondary" @click="later">
          {{ translate('notifications.request.decideLater') }}
        </DsButton>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.critical-modal {
  position: fixed;
  inset: 0;
  z-index: var(--orbit-z-modal, 400);
  display: grid;
  place-items: center;
  padding: var(--orbit-space-4);
  overflow: auto;
}
.critical-modal__overlay {
  position: absolute;
  inset: 0;
  background-color: color-mix(in srgb, var(--orbit-color-background-primary) 60%, transparent);
}
.critical-modal__dialog {
  position: relative;
  width: min(var(--orbit-layout-panel-wide), calc(100vw - 2 * var(--orbit-space-4)));
  max-width: calc(100vw - 2 * var(--orbit-space-4));
  max-height: calc(100dvh - 2 * var(--orbit-space-4));
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-6);
  background-color: var(--orbit-color-surface-secondary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-xl);
  box-shadow: var(--orbit-shadow-lg);
}
.critical-modal__title {
  margin: 0;
  font-size: var(--orbit-type-title-lg-size);
  line-height: var(--orbit-type-title-lg-line-height);
  color: var(--orbit-color-text-primary);
}
.critical-modal__description {
  margin: var(--orbit-space-1) 0 0;
  font-size: var(--orbit-type-body-md-size);
  color: var(--orbit-color-text-secondary);
}
.critical-modal__footer {
  display: flex;
  justify-content: flex-end;
}
@media (max-width: 1279px) {
  .critical-modal__dialog {
    width: 100%;
    max-height: 100vh;
    border-radius: 0;
  }
  .critical-modal__footer {
    flex-direction: column;
  }
}
</style>
