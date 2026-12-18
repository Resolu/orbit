<script setup lang="ts">
import { computed, useId } from 'vue'

import DsField from './DsField.vue'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string
    id?: string
    type?: 'text' | 'email' | 'url' | 'password' | 'number'
    placeholder?: string
    required?: boolean
    disabled?: boolean
    readonly?: boolean
    error?: string
    hint?: string
    description?: string
    mono?: boolean
    size?: 'sm' | 'md' | 'lg'
  }>(),
  {
    type: 'text',
    placeholder: '',
    required: false,
    disabled: false,
    readonly: false,
    error: '',
    hint: '',
    description: '',
    mono: false,
    size: 'md',
  },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const autoId = useId()
const inputId = computed(() => props.id || `ds-input-${autoId}`)
</script>

<template>
  <DsField
    :id="inputId"
    v-slot="{ describedBy, invalid }"
    :label="props.label"
    :required="props.required"
    :error="props.error"
    :hint="props.hint"
    :description="props.description"
  >
    <input
      :id="inputId"
      class="ds-input"
      :class="[`ds-input--${props.size}`, { 'ds-input--mono': props.mono }]"
      :type="props.type"
      :value="props.modelValue"
      :placeholder="props.placeholder || undefined"
      :required="props.required"
      :disabled="props.disabled"
      :readonly="props.readonly"
      :aria-invalid="invalid ? 'true' : undefined"
      :aria-describedby="describedBy"
      :aria-required="props.required ? 'true' : undefined"
      @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)"
    />
  </DsField>
</template>
