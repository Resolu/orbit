<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'
import { useToastStore, type Toast } from '@/stores/toasts'

import type { FeedbackLevel } from '../types'

const store = useToastStore()
const glyphs: Record<FeedbackLevel, IconName> = {
  success: 'success',
  warning: 'warning',
  error: 'error',
  info: 'info',
}

const label = (toast: Toast): string => toast.title || toast.message

function onEscape(event: KeyboardEvent, id: number): void {
  event.stopPropagation()
  store.dismiss(id)
}

const toasts = computed(() => store.toasts)
</script>

<template>
  <section
    class="ds-toast-region"
    :aria-label="translate('ds.toast.region')"
    data-testid="toast-region"
  >
    <!-- TOAST-001..004: bottom-right, max 3, aria-live, Escape closes the focused toast. -->
    <div
      v-for="toast in toasts"
      :key="toast.id"
      class="ds-toast"
      :class="`ds-toast--${toast.level}`"
      :role="toast.level === 'error' ? 'alert' : 'status'"
      :aria-live="toast.level === 'error' ? 'assertive' : 'polite'"
      :data-testid="`toast-${toast.id}`"
      tabindex="0"
      @mouseenter="store.pause(toast.id)"
      @mouseleave="store.resume(toast.id)"
      @focusin="store.pause(toast.id)"
      @focusout="store.resume(toast.id)"
      @keydown.escape="onEscape($event, toast.id)"
    >
      <span class="ds-toast__icon" aria-hidden="true">
        <component :is="icon(glyphs[toast.level])" :size="ICON_SIZES.md" />
      </span>
      <div class="ds-toast__body">
        <strong v-if="toast.title" class="ds-toast__title">{{ toast.title }}</strong>
        <span class="ds-toast__message">{{ toast.message }}</span>
      </div>
      <button
        type="button"
        class="ds-input-group__action ds-toast__close"
        :aria-label="translate('ds.toast.closeLabel', { label: label(toast) })"
        @click="store.dismiss(toast.id)"
      >
        <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>
