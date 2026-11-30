<script setup lang="ts">
import { nextTick, ref } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import type { MenuItem } from '../types'
import DsActionMenu from './DsActionMenu.vue'
import DsButton from './DsButton.vue'

const props = withDefaults(
  defineProps<{ label: string; items: MenuItem[]; disabled?: boolean }>(),
  { disabled: false },
)
const emit = defineEmits<{ select: [item: MenuItem] }>()

const open = ref(false)
const trigger = ref<InstanceType<typeof DsButton> | null>(null)

function toggle(): void {
  if (!props.disabled) open.value = !open.value
}

function close(): void {
  open.value = false
  void nextTick(() => trigger.value?.$el?.focus())
}

function onSelect(item: MenuItem): void {
  emit('select', item)
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    open.value = true
  }
}

useEscapeLayer(open, close)
</script>

<template>
  <div class="ds-dropdown-button">
    <DsButton
      ref="trigger"
      :disabled="props.disabled"
      aria-haspopup="menu"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-label="props.label"
      @click="toggle"
      @keydown="onKeydown"
    >
      <span>{{ props.label }}</span>
      <template #icon>
        <component :is="icon('chevronDown')" :size="ICON_SIZES.sm" />
      </template>
    </DsButton>
    <DsActionMenu
      :open="open"
      :items="props.items"
      :aria-label="translate('ds.menu.label')"
      @select="onSelect"
      @close="close"
    />
  </div>
</template>
