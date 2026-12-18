<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

import type { FeedbackLevel } from '../types'

const props = withDefaults(
  defineProps<{
    level?: FeedbackLevel
    title?: string
    description?: string
    dismissible?: boolean
  }>(),
  { level: 'info', title: '', description: '', dismissible: false },
)
const emit = defineEmits<{ dismiss: [] }>()

const glyphs: Record<FeedbackLevel, IconName> = {
  success: 'success',
  warning: 'warning',
  error: 'error',
  info: 'info',
}
// ALERT-001 / COLOR-006: the level always carries a glyph, never colour alone.
const glyph = computed(() => glyphs[props.level])
const role = computed(() =>
  props.level === 'error' || props.level === 'warning' ? 'alert' : 'status',
)
</script>

<template>
  <div
    class="ds-alert"
    :class="`ds-alert--${props.level}`"
    :role="role"
    :aria-live="role === 'alert' ? 'assertive' : 'polite'"
  >
    <span class="ds-alert__icon" aria-hidden="true">
      <component :is="icon(glyph)" :size="ICON_SIZES.md" />
    </span>
    <div class="ds-alert__body">
      <strong v-if="props.title" class="ds-alert__title">{{ props.title }}</strong>
      <span v-if="props.description" class="ds-alert__description">{{ props.description }}</span>
      <slot />
      <div v-if="$slots.actions" class="ds-alert__actions"><slot name="actions" /></div>
    </div>
    <button
      v-if="props.dismissible"
      type="button"
      class="ds-input-group__action"
      :aria-label="translate('ds.common.dismiss')"
      @click="emit('dismiss')"
    >
      <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
    </button>
  </div>
</template>
