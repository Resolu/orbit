<script setup lang="ts">
import { computed, useId } from 'vue'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: boolean
    description?: string
    error?: string
    disabled?: boolean
    readonly?: boolean
  }>(),
  { description: '', error: '', disabled: false, readonly: false },
)
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const autoId = useId()
const descriptionId = `${autoId}-description`
const errorId = `${autoId}-error`
const describedBy = computed(
  () =>
    [props.description ? descriptionId : '', props.error ? errorId : '']
      .filter(Boolean)
      .join(' ') || undefined,
)

function toggle(): void {
  if (props.disabled || props.readonly) return
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <div class="ds-toggle-row">
    <div class="ds-check__body">
      <span :id="`${autoId}-label`" class="ds-check__label">{{ props.label }}</span>
      <span v-if="props.description" :id="descriptionId" class="ds-check__description">
        {{ props.description }}
      </span>
      <span v-if="props.error" :id="errorId" class="ds-field__error">{{ props.error }}</span>
    </div>
    <button
      type="button"
      class="ds-toggle"
      role="switch"
      :aria-checked="props.modelValue ? 'true' : 'false'"
      :aria-labelledby="`${autoId}-label`"
      :aria-describedby="describedBy"
      :aria-readonly="props.readonly ? 'true' : undefined"
      :disabled="props.disabled"
      @click="toggle"
    >
      <span class="ds-toggle__thumb" aria-hidden="true" />
    </button>
  </div>
</template>
