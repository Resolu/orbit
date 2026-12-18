<script setup lang="ts">
import { computed, onUnmounted, ref, useId } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'

import { DS_BEHAVIOUR } from '../constants'

const props = withDefaults(
  defineProps<{
    label: string
    description?: string
    /** TIP-001: 300 ms by default; overridable for tests. */
    delayMs?: number
    disabled?: boolean
  }>(),
  { delayMs: DS_BEHAVIOUR.tooltipDelayMs, disabled: false },
)

const tooltipId = useId()
const trigger = ref<HTMLElement | null>(null)
const visible = ref(false)
const position = ref<{ top: string; left: string }>({ top: '0px', left: '0px' })
let timer: ReturnType<typeof setTimeout> | null = null

const rich = computed(() => Boolean(props.description))

function clearTimer(): void {
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

function place(): void {
  const node = trigger.value
  if (!node) return
  const rect = node.getBoundingClientRect()
  position.value = {
    top: `calc(${Math.round(rect.bottom)}px + var(--orbit-space-1))`,
    left: `${Math.round(rect.left + rect.width / 2)}px`,
  }
}

function scheduleShow(): void {
  if (props.disabled || props.label.length === 0) return
  clearTimer()
  timer = setTimeout(() => {
    place()
    visible.value = true
  }, props.delayMs)
}

function hide(): void {
  clearTimer()
  visible.value = false
}

function onMouseenter(): void {
  scheduleShow()
}
function onMouseleave(): void {
  hide()
}
function onFocusin(): void {
  scheduleShow()
}
function onFocusout(): void {
  hide()
}

useEscapeLayer(
  computed(() => visible.value),
  () => hide(),
)

onUnmounted(clearTimer)
</script>

<template>
  <span
    ref="trigger"
    class="ds-tooltip-trigger"
    @mouseenter="onMouseenter"
    @mouseleave="onMouseleave"
    @focusin="onFocusin"
    @focusout="onFocusout"
  >
    <slot :tooltip-id="tooltipId" />
  </span>

  <div v-if="visible" :id="tooltipId" class="ds-tooltip" role="tooltip" :style="position">
    <span class="ds-tooltip__label">{{ props.label }}</span>
    <span v-if="rich" class="ds-tooltip__description">{{ props.description }}</span>
  </div>
</template>
