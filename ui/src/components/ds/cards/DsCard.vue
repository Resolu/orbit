<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    title?: string
    interactive?: boolean
    selected?: boolean
    failed?: boolean
    failedLabel?: string
  }>(),
  { title: '', interactive: false, selected: false, failed: false, failedLabel: '' },
)
const emit = defineEmits<{ activate: [] }>()

const tabindex = computed(() => (props.interactive ? 0 : undefined))
const role = computed(() => (props.interactive ? 'button' : undefined))

function activate(): void {
  if (props.interactive) emit('activate')
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.interactive) return
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    activate()
  }
}
</script>

<template>
  <div
    class="ds-card"
    :class="{
      'ds-card--interactive': props.interactive,
      'ds-card--selected': props.selected,
      'ds-card--failed': props.failed,
    }"
    :role="role"
    :tabindex="tabindex"
    @click="activate"
    @keydown="onKeydown"
  >
    <div v-if="props.title || $slots.header || props.failed" class="ds-card__header">
      <span
        v-if="props.failed"
        class="ds-card__status"
        :title="props.failedLabel || translate('ds.status.failed')"
      >
        <component :is="icon('error')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </span>
      <span v-if="props.title" class="ds-card__title">{{ props.title }}</span>
      <slot name="header" />
      <div v-if="$slots.actions" class="ds-card__actions"><slot name="actions" /></div>
    </div>
    <slot />
  </div>
</template>
