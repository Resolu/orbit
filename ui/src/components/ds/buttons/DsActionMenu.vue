<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

import type { MenuItem } from '../types'

const props = defineProps<{ open: boolean; items: MenuItem[] }>()
const emit = defineEmits<{
  select: [item: MenuItem]
  close: []
}>()

const menu = ref<HTMLElement | null>(null)
const activeIndex = ref(0)

const enabledIndexes = computed(() =>
  props.items.reduce<number[]>((indexes, item, index) => {
    if (!item.disabled) indexes.push(index)
    return indexes
  }, []),
)

function focusActive(): void {
  menu.value?.querySelector<HTMLButtonElement>(`[data-menu-index="${activeIndex.value}"]`)?.focus()
}

function openAt(index: number): void {
  activeIndex.value = Math.max(0, index)
  void nextTick(focusActive)
}

watch(
  () => props.open,
  (open) => {
    if (open) openAt(enabledIndexes.value[0] ?? 0)
  },
  { immediate: true },
)

function close(): void {
  emit('close')
}

function move(delta: number): void {
  const enabled = enabledIndexes.value
  if (enabled.length === 0) return
  const current = enabled.indexOf(activeIndex.value)
  const next = current === -1 ? 0 : (current + delta + enabled.length) % enabled.length
  activeIndex.value = enabled[next] ?? 0
  void nextTick(focusActive)
}

function onKeydown(event: KeyboardEvent): void {
  switch (event.key) {
    case 'ArrowDown':
      event.preventDefault()
      move(1)
      break
    case 'ArrowUp':
      event.preventDefault()
      move(-1)
      break
    case 'Home':
      event.preventDefault()
      openAt(enabledIndexes.value[0] ?? 0)
      break
    case 'End':
      event.preventDefault()
      openAt(enabledIndexes.value[enabledIndexes.value.length - 1] ?? 0)
      break
    case 'Escape':
      event.preventDefault()
      event.stopPropagation()
      close()
      break
    case 'Tab':
      close()
      break
    default:
      break
  }
}

function choose(item: MenuItem): void {
  if (item.disabled) return
  emit('select', item)
  close()
}

function iconFor(name: string | undefined): IconName | null {
  return name ? (name as IconName) : null
}

function onDocumentPointer(event: MouseEvent): void {
  if (!props.open) return
  const target = event.target as Node | null
  if (target && menu.value?.parentElement?.contains(target)) return
  close()
}

useEscapeLayer(
  computed(() => props.open),
  () => close(),
)

onMounted(() => document.addEventListener('mousedown', onDocumentPointer, true))
onUnmounted(() => document.removeEventListener('mousedown', onDocumentPointer, true))
</script>

<template>
  <div v-if="props.open" ref="menu" class="ds-menu" role="menu" tabindex="-1" @keydown="onKeydown">
    <template v-for="(item, index) in props.items" :key="item.id">
      <div v-if="item.separatorBefore" class="ds-menu__divider" role="separator" />
      <button
        type="button"
        class="ds-menu__item"
        :class="{ 'ds-menu__item--danger': item.danger }"
        role="menuitem"
        tabindex="-1"
        :data-menu-index="index"
        :disabled="item.disabled"
        :aria-disabled="item.disabled ? 'true' : undefined"
        @click="choose(item)"
      >
        <component
          :is="icon(iconFor(item.icon) ?? 'moreActions')"
          v-if="item.icon"
          :size="ICON_SIZES.sm"
          aria-hidden="true"
        />
        <span>{{ item.label }}</span>
      </button>
    </template>
  </div>
</template>
