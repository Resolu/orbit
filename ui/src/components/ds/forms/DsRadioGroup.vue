<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'

import { icon, ICON_SIZES } from '@/icons/registry'
import type { RadioOption } from '../types'

const props = withDefaults(
  defineProps<{
    legend: string
    modelValue: string
    options: RadioOption[]
    name?: string
    required?: boolean
    disabled?: boolean
  }>(),
  { required: false, disabled: false },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const autoId = useId()
const groupName = computed(() => props.name || `ds-radio-${autoId}`)
const inputs = ref<HTMLInputElement[]>([])

function choose(value: string): void {
  emit('update:modelValue', value)
}

/** CHECK-002 / A11Y-008: arrows move the selection inside the radio group. */
function onKeydown(event: KeyboardEvent, index: number): void {
  const enabled = props.options.reduce<number[]>((indexes, option, current) => {
    if (!option.disabled && !props.disabled) indexes.push(current)
    return indexes
  }, [])
  if (enabled.length === 0) return
  const current = enabled.indexOf(index)
  let target = -1
  if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
    target = enabled[(current + 1) % enabled.length] ?? -1
  } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
    target = enabled[(current - 1 + enabled.length) % enabled.length] ?? -1
  } else if (event.key === 'Home') {
    target = enabled[0] ?? -1
  } else if (event.key === 'End') {
    target = enabled[enabled.length - 1] ?? -1
  }
  if (target < 0) return
  event.preventDefault()
  const option = props.options[target]
  if (!option) return
  choose(option.value)
  void nextTick(() => inputs.value[target]?.focus())
}
</script>

<template>
  <fieldset class="ds-radio-group">
    <legend class="ds-field__label">
      {{ props.legend }}
      <span v-if="props.required" class="ds-field__required" aria-hidden="true">*</span>
    </legend>
    <div
      v-for="(option, index) in props.options"
      :key="option.value"
      class="ds-check"
      :class="{ 'ds-check--error': false }"
    >
      <input
        :id="`${groupName}-${option.value}`"
        ref="inputs"
        class="ds-check__input"
        type="radio"
        :name="groupName"
        :value="option.value"
        :checked="option.value === props.modelValue"
        :required="props.required"
        :disabled="props.disabled || option.disabled"
        @change="choose(option.value)"
        @keydown="onKeydown($event, index)"
      />
      <label
        :for="`${groupName}-${option.value}`"
        class="ds-check__box ds-check__box--radio"
        aria-hidden="true"
      >
        <component
          :is="icon('check')"
          v-if="option.value === props.modelValue"
          :size="ICON_SIZES.sm"
        />
      </label>
      <div class="ds-check__body">
        <label :for="`${groupName}-${option.value}`" class="ds-check__label">
          {{ option.label }}
        </label>
        <span v-if="option.description" class="ds-check__description">{{
          option.description
        }}</span>
      </div>
    </div>
  </fieldset>
</template>
