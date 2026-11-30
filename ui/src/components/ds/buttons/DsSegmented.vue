<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { translate } from '@/i18n'
import type { SegmentedOption } from '../types'

const props = withDefaults(
  defineProps<{ modelValue: string; options: SegmentedOption[]; label?: string }>(),
  { label: '' },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const buttons = ref<HTMLButtonElement[]>([])
const selectedIndex = computed(() =>
  props.options.findIndex((option) => option.value === props.modelValue),
)

function enabledIndexes(): number[] {
  return props.options.reduce<number[]>((indexes, option, index) => {
    if (!option.disabled) indexes.push(index)
    return indexes
  }, [])
}

function select(index: number): void {
  const option = props.options[index]
  if (!option || option.disabled) return
  emit('update:modelValue', option.value)
  void nextTick(() => buttons.value[index]?.focus())
}

/** BTN-013/014, A11Y-008: exclusive choice with the radiogroup keyboard pattern. */
function onKeydown(event: KeyboardEvent, index: number): void {
  const enabled = enabledIndexes()
  if (enabled.length === 0) return
  const current = enabled.indexOf(index)
  const focusAt = (target: number) => {
    const next = enabled[target]
    if (next !== undefined) {
      buttons.value[next]?.focus()
      select(next)
    }
  }
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowDown':
      event.preventDefault()
      focusAt((current + 1) % enabled.length)
      break
    case 'ArrowLeft':
    case 'ArrowUp':
      event.preventDefault()
      focusAt((current - 1 + enabled.length) % enabled.length)
      break
    case 'Home':
      event.preventDefault()
      focusAt(0)
      break
    case 'End':
      event.preventDefault()
      focusAt(enabled.length - 1)
      break
    case ' ':
    case 'Enter':
      event.preventDefault()
      select(index)
      break
    default:
      break
  }
}
</script>

<template>
  <div
    class="ds-segmented"
    role="radiogroup"
    :aria-label="props.label || translate('ds.menu.label')"
  >
    <button
      v-for="(option, index) in props.options"
      :key="option.value"
      ref="buttons"
      type="button"
      class="ds-segmented__button"
      :class="{ 'ds-segmented__button--active': option.value === props.modelValue }"
      role="radio"
      :aria-checked="option.value === props.modelValue ? 'true' : 'false'"
      :disabled="option.disabled"
      :tabindex="index === selectedIndex ? 0 : -1"
      @click="select(index)"
      @keydown="onKeydown($event, index)"
    >
      {{ option.label }}
    </button>
  </div>
</template>
