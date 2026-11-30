<script setup lang="ts">
import { computed, useId } from 'vue'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: number
    min?: number
    max?: number
    step?: number
    disabled?: boolean
    error?: string
    showValue?: boolean
    formatValue?: (value: number) => string
  }>(),
  {
    min: 0,
    max: 100,
    step: 1,
    disabled: false,
    error: '',
    showValue: true,
    formatValue: (value: number) => String(value),
  },
)
const emit = defineEmits<{ 'update:modelValue': [value: number] }>()
const autoId = useId()
const inputId = `ds-slider-${autoId}`

const clamped = computed(() => Math.min(props.max, Math.max(props.min, props.modelValue)))
const percentage = computed(() =>
  props.max === props.min ? 0 : ((clamped.value - props.min) / (props.max - props.min)) * 100,
)

function setValue(value: number): void {
  const bounded = Math.min(props.max, Math.max(props.min, value))
  const stepped = Math.round((bounded - props.min) / props.step) * props.step + props.min
  emit('update:modelValue', Math.min(props.max, Math.max(props.min, Number(stepped.toFixed(10)))))
}

function onKeydown(event: KeyboardEvent): void {
  if (props.disabled) return
  const big = props.step * 10
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowUp':
      event.preventDefault()
      setValue(clamped.value + props.step)
      break
    case 'ArrowLeft':
    case 'ArrowDown':
      event.preventDefault()
      setValue(clamped.value - props.step)
      break
    case 'PageUp':
      event.preventDefault()
      setValue(clamped.value + big)
      break
    case 'PageDown':
      event.preventDefault()
      setValue(clamped.value - big)
      break
    case 'Home':
      event.preventDefault()
      setValue(props.min)
      break
    case 'End':
      event.preventDefault()
      setValue(props.max)
      break
    default:
      break
  }
}
</script>

<template>
  <div class="ds-field">
    <label class="ds-field__label" :for="inputId">{{ props.label }}</label>
    <div class="ds-slider">
      <input
        :id="inputId"
        class="ds-slider__input"
        type="range"
        :min="props.min"
        :max="props.max"
        :step="props.step"
        :value="clamped"
        :disabled="props.disabled"
        :aria-valuenow="clamped"
        :aria-valuemin="props.min"
        :aria-valuemax="props.max"
        :aria-valuetext="props.formatValue(clamped)"
        :aria-invalid="props.error ? 'true' : undefined"
        :style="{ backgroundSize: `${percentage}% 100%` }"
        @input="setValue(Number(($event.target as HTMLInputElement).value))"
        @keydown="onKeydown"
      />
      <span v-if="props.showValue" class="ds-slider__value" data-testid="slider-value">
        {{ props.formatValue(clamped) }}
      </span>
    </div>
    <span v-if="props.error" class="ds-field__error">{{ props.error }}</span>
  </div>
</template>
