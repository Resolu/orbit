<script setup lang="ts">
import { nextTick, ref } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import type { MenuItem } from '../types'
import DsActionMenu from './DsActionMenu.vue'
import DsButton from './DsButton.vue'

const props = withDefaults(
  defineProps<{
    label: string
    items: MenuItem[]
    disabled?: boolean
    variant?: 'primary' | 'secondary'
  }>(),
  { disabled: false, variant: 'primary' },
)
const emit = defineEmits<{ action: []; select: [item: MenuItem] }>()

const wrapper = ref<HTMLElement | null>(null)
const open = ref(false)

function mainButton(): HTMLButtonElement | null {
  return wrapper.value?.querySelector<HTMLButtonElement>('.ds-split-button__main') ?? null
}
function chevronButton(): HTMLButtonElement | null {
  return wrapper.value?.querySelector<HTMLButtonElement>('.ds-split-button__chevron') ?? null
}

/** BTN-010: one tab stop; ArrowRight moves focus to the chevron segment. */
function onMainKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
    event.preventDefault()
    chevronButton()?.focus()
  }
}

function onChevronKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    mainButton()?.focus()
    return
  }
  if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') {
    event.preventDefault()
    open.value = true
  }
}

function close(): void {
  open.value = false
  void nextTick(() => mainButton()?.focus())
}

useEscapeLayer(open, close)
</script>

<template>
  <div ref="wrapper" class="ds-split-button">
    <DsButton
      class="ds-split-button__main"
      :variant="props.variant"
      :disabled="props.disabled"
      @click="emit('action')"
      @keydown="onMainKeydown"
    >
      {{ props.label }}
    </DsButton>
    <DsButton
      class="ds-split-button__chevron"
      :variant="props.variant"
      :disabled="props.disabled"
      tabindex="-1"
      aria-haspopup="menu"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-label="translate('ds.common.menuSuffix', { label: props.label })"
      @keydown="onChevronKeydown"
      @click="open = !open"
    >
      <template #icon>
        <component :is="icon('chevronDown')" :size="ICON_SIZES.sm" />
      </template>
    </DsButton>
    <DsActionMenu
      :open="open"
      :items="props.items"
      @select="emit('select', $event)"
      @close="close"
    />
  </div>
</template>
