<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import { DS_BEHAVIOUR } from '../constants'
import { PANEL_WIDTHS } from '../density'

const STORAGE_KEY = 'orbit.sidePanel.width'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    side?: 'left' | 'right'
    overlay?: boolean
    persistKey?: string
  }>(),
  { side: 'right', overlay: false, persistKey: STORAGE_KEY },
)
const emit = defineEmits<{ 'update:width': [value: number]; close: [] }>()

const width = ref(PANEL_WIDTHS.default)
const dragStartX = ref(0)
const dragStartWidth = ref(0)
const dragging = ref(false)

const clamped = computed(() =>
  Math.min(PANEL_WIDTHS.wide, Math.max(PANEL_WIDTHS.min, Math.round(width.value))),
)

function restore(): void {
  try {
    const saved = Number.parseInt(localStorage.getItem(props.persistKey) ?? '', 10)
    if (!Number.isNaN(saved)) {
      width.value = Math.min(PANEL_WIDTHS.wide, Math.max(PANEL_WIDTHS.min, saved))
      // A stale value outside the token range is repaired on restore.
      if (width.value !== saved) localStorage.setItem(props.persistKey, String(width.value))
    }
  } catch {
    // Storage unavailable: the default width still applies.
  }
}

function setWidth(value: number): void {
  width.value = Math.min(PANEL_WIDTHS.wide, Math.max(PANEL_WIDTHS.min, Math.round(value)))
  emit('update:width', width.value)
  try {
    localStorage.setItem(props.persistKey, String(width.value))
  } catch {
    // Ignore storage failures (private mode, quota).
  }
}

function resetWidth(): void {
  setWidth(PANEL_WIDTHS.default)
}

function startDrag(event: PointerEvent): void {
  dragging.value = true
  dragStartX.value = event.clientX
  dragStartWidth.value = width.value
  document.addEventListener('pointermove', onDrag)
  document.addEventListener('pointerup', stopDrag)
}

function onDrag(event: PointerEvent): void {
  if (!dragging.value) return
  const delta =
    props.side === 'right' ? dragStartX.value - event.clientX : event.clientX - dragStartX.value
  setWidth(dragStartWidth.value + delta)
}

function stopDrag(): void {
  dragging.value = false
  document.removeEventListener('pointermove', onDrag)
  document.removeEventListener('pointerup', stopDrag)
}

/** A11Y-016 / CARD-008: full keyboard alternative to dragging. */
function onHandleKeydown(event: KeyboardEvent): void {
  const grow = props.side === 'right' ? 'ArrowLeft' : 'ArrowRight'
  const shrink = props.side === 'right' ? 'ArrowRight' : 'ArrowLeft'
  if (event.key === grow) {
    event.preventDefault()
    setWidth(width.value + DS_BEHAVIOUR.sidePanelKeyboardStep)
  } else if (event.key === shrink) {
    event.preventDefault()
    setWidth(width.value - DS_BEHAVIOUR.sidePanelKeyboardStep)
  } else if (event.key === 'Home') {
    event.preventDefault()
    setWidth(PANEL_WIDTHS.min)
  } else if (event.key === 'End') {
    event.preventDefault()
    setWidth(PANEL_WIDTHS.wide)
  }
}

watch(
  () => props.persistKey,
  () => restore(),
)
useEscapeLayer(
  computed(() => props.open),
  () => emit('close'),
)

onMounted(restore)
onUnmounted(stopDrag)
</script>

<template>
  <aside
    v-if="props.open"
    class="ds-side-panel"
    :class="{
      'ds-side-panel--left': props.side === 'left',
      'ds-side-panel--overlay': props.overlay,
    }"
    :style="{ '--ds-side-panel-width': `${clamped}px` }"
    :aria-label="props.title"
  >
    <button
      type="button"
      class="ds-side-panel__handle"
      role="separator"
      aria-orientation="vertical"
      :aria-label="translate('ds.panel.resize')"
      :aria-valuemin="PANEL_WIDTHS.min"
      :aria-valuemax="PANEL_WIDTHS.wide"
      :aria-valuenow="clamped"
      :aria-valuetext="`${clamped}px`"
      :title="translate('ds.panel.reset')"
      @pointerdown.prevent="startDrag"
      @dblclick="resetWidth"
      @keydown="onHandleKeydown"
    />
    <header class="ds-side-panel__header">
      <h2 class="ds-side-panel__title">{{ props.title }}</h2>
      <slot name="actions" />
      <button
        type="button"
        class="ds-input-group__action ds-toast__close"
        :aria-label="translate('ds.panel.close')"
        @click="emit('close')"
      >
        <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>
    </header>
    <div class="ds-side-panel__body"><slot /></div>
  </aside>
  <div v-if="props.open && props.overlay" class="ds-side-panel__overlay" @click="emit('close')" />
</template>
