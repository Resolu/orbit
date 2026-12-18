<script setup lang="ts">
import { computed } from 'vue'

import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    id: string
    label: string
    required?: boolean
    error?: string
    hint?: string
    description?: string
  }>(),
  { required: false, error: '', hint: '', description: '' },
)

/** FORM-001/003: label above the control, error linked through aria-describedby. */
const describedBy = computed(() =>
  [props.hint ? `${props.id}-hint` : '', props.error ? `${props.id}-error` : '']
    .filter(Boolean)
    .join(' '),
)
</script>

<template>
  <div class="ds-field">
    <label class="ds-field__label" :for="props.id">
      {{ props.label }}
      <span v-if="props.required" class="ds-field__required" aria-hidden="true">*</span>
    </label>
    <slot :described-by="describedBy || undefined" :invalid="Boolean(props.error)" />
    <span v-if="props.description" class="ds-field__description">{{ props.description }}</span>
    <span v-if="props.hint" :id="`${props.id}-hint`" class="ds-field__hint">{{ props.hint }}</span>
    <span v-if="props.error" :id="`${props.id}-error`" class="ds-field__error" role="alert">
      <component :is="icon('error')" :size="ICON_SIZES.sm" aria-hidden="true" />
      {{ props.error }}
    </span>
  </div>
</template>
