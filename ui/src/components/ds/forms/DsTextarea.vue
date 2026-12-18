<script setup lang="ts">
import { computed, useId } from 'vue'

import DsField from './DsField.vue'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string
    id?: string
    placeholder?: string
    rows?: number
    required?: boolean
    disabled?: boolean
    readonly?: boolean
    error?: string
    hint?: string
    description?: string
  }>(),
  {
    placeholder: '',
    rows: 3,
    required: false,
    disabled: false,
    readonly: false,
    error: '',
    hint: '',
    description: '',
  },
)
const emit = defineEmits<{
  'update:modelValue': [value: string]
  submit: []
}>()
const autoId = useId()
const inputId = computed(() => props.id || `ds-textarea-${autoId}`)

/** INPUT-004: Ctrl/Cmd+Enter submits without stealing plain Enter for newlines. */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    emit('submit')
  }
}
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
    <textarea
      :id="inputId"
      class="ds-textarea"
      :value="props.modelValue"
      :rows="props.rows"
      :placeholder="props.placeholder || undefined"
      :required="props.required"
      :disabled="props.disabled"
      :readonly="props.readonly"
      :aria-invalid="invalid ? 'true' : undefined"
      :aria-describedby="describedBy"
      :aria-required="props.required ? 'true' : undefined"
      @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
      @keydown="onKeydown"
    />
  </DsField>
</template>
