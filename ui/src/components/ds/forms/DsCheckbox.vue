<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'

import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: boolean
    description?: string
    error?: string
    disabled?: boolean
    readonly?: boolean
    indeterminate?: boolean
    required?: boolean
    hideLabel?: boolean
  }>(),
  {
    description: '',
    error: '',
    disabled: false,
    readonly: false,
    indeterminate: false,
    required: false,
    hideLabel: false,
  },
)
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const autoId = useId()
const inputId = `ds-checkbox-${autoId}`
const input = ref<HTMLInputElement | null>(null)

watch(
  () => props.indeterminate,
  (value) => {
    if (input.value) input.value.indeterminate = value
  },
  { immediate: true, flush: 'post' },
)

const describedBy = computed(
  () =>
    [props.description ? `${inputId}-description` : '', props.error ? `${inputId}-error` : '']
      .filter(Boolean)
      .join(' ') || undefined,
)

function onChange(event: Event): void {
  if (props.readonly) return
  emit('update:modelValue', (event.target as HTMLInputElement).checked)
}
</script>

<template>
  <div class="ds-check" :class="{ 'ds-check--error': Boolean(props.error) }">
    <input
      :id="inputId"
      ref="input"
      class="ds-check__input"
      type="checkbox"
      :checked="props.modelValue"
      :disabled="props.disabled"
      :readonly="props.readonly"
      :required="props.required"
      :aria-checked="props.indeterminate ? 'mixed' : undefined"
      :aria-describedby="describedBy"
      :aria-invalid="props.error ? 'true' : undefined"
      @change="onChange"
    />
    <label :for="inputId" class="ds-check__box" :class="{ 'ds-check__box--radio': false }">
      <component
        :is="icon('minus')"
        v-if="props.indeterminate"
        :size="ICON_SIZES.sm"
        aria-hidden="true"
      />
      <component
        :is="icon('check')"
        v-else-if="props.modelValue"
        :size="ICON_SIZES.sm"
        aria-hidden="true"
      />
    </label>
    <div class="ds-check__body">
      <label
        :for="inputId"
        class="ds-check__label"
        :class="{ 'ds-visually-hidden': props.hideLabel }"
      >
        {{ props.label }}
      </label>
      <span v-if="props.description" :id="`${inputId}-description`" class="ds-check__description">
        {{ props.description }}
      </span>
      <span v-if="props.error" :id="`${inputId}-error`" class="ds-field__error">
        {{ props.error }}
      </span>
    </div>
  </div>
</template>
