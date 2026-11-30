<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import DsField from './DsField.vue'
import type { SelectOption } from '../types'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string[]
    options: SelectOption[]
    id?: string
    placeholder?: string
    required?: boolean
    disabled?: boolean
    error?: string
    hint?: string
    description?: string
  }>(),
  {
    placeholder: '',
    required: false,
    disabled: false,
    error: '',
    hint: '',
    description: '',
  },
)
const emit = defineEmits<{ 'update:modelValue': [value: string[]] }>()

const autoId = useId()
const fieldId = computed(() => props.id || `ds-multiselect-${autoId}`)
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const open = ref(false)
const activeIndex = ref(0)

const selectedOptions = computed(() =>
  props.modelValue
    .map((value) => props.options.find((option) => option.value === value))
    .filter((option): option is SelectOption => Boolean(option)),
)
const accessibleName = computed(
  () =>
    `${props.label} — ${translate('ds.select.selectedCount', { count: props.modelValue.length })}`,
)

watch(open, (value) => {
  if (!value) return
  const enabled = props.options.findIndex((option) => !option.disabled)
  activeIndex.value = Math.max(0, enabled)
})

function openPanel(): void {
  if (!props.disabled) open.value = true
}

function closePanel(): void {
  open.value = false
  void nextTick(() => trigger.value?.focus())
}

function toggleValue(value: string): void {
  const next = props.modelValue.includes(value)
    ? props.modelValue.filter((entry) => entry !== value)
    : [...props.modelValue, value]
  emit('update:modelValue', next)
}

function removeValue(value: string): void {
  emit(
    'update:modelValue',
    props.modelValue.filter((entry) => entry !== value),
  )
}

function move(delta: number): void {
  const options = props.options
  if (options.length === 0) return
  let next = activeIndex.value
  for (let step = 0; step < options.length; step += 1) {
    next = (next + delta + options.length) % options.length
    if (!options[next]?.disabled) break
  }
  activeIndex.value = next
}

function onTriggerKeydown(event: KeyboardEvent): void {
  if (props.disabled) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (!open.value) openPanel()
    else move(event.key === 'ArrowDown' ? 1 : -1)
    return
  }
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (!open.value) {
      openPanel()
      return
    }
    const option = props.options[activeIndex.value]
    if (option) toggleValue(option.value)
    return
  }
  if (event.key === 'Backspace' && props.modelValue.length > 0) {
    event.preventDefault()
    const last = props.modelValue[props.modelValue.length - 1]
    if (last !== undefined) removeValue(last)
  }
}

function onPanelKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    move(event.key === 'ArrowDown' ? 1 : -1)
  } else if (event.key === 'Home') {
    event.preventDefault()
    activeIndex.value = 0
  } else if (event.key === 'End') {
    event.preventDefault()
    activeIndex.value = Math.max(0, props.options.length - 1)
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    const option = props.options[activeIndex.value]
    if (option) toggleValue(option.value)
  }
}

function onDocumentPointer(event: MouseEvent): void {
  if (!open.value) return
  if (root.value?.contains(event.target as Node)) return
  closePanel()
}

useEscapeLayer(open, closePanel)
onMounted(() => document.addEventListener('mousedown', onDocumentPointer, true))
onUnmounted(() => document.removeEventListener('mousedown', onDocumentPointer, true))
</script>

<template>
  <DsField
    :id="fieldId"
    v-slot="{ describedBy, invalid }"
    :label="props.label"
    :required="props.required"
    :error="props.error"
    :hint="props.hint"
    :description="props.description"
  >
    <div ref="root" class="ds-select">
      <button
        :id="fieldId"
        ref="trigger"
        type="button"
        class="ds-select__trigger"
        :disabled="props.disabled"
        role="combobox"
        aria-haspopup="listbox"
        :aria-expanded="open ? 'true' : 'false'"
        :aria-controls="`${fieldId}-listbox`"
        :aria-label="accessibleName"
        :aria-invalid="invalid ? 'true' : undefined"
        :aria-describedby="describedBy"
        :aria-required="props.required ? 'true' : undefined"
        @click="open ? closePanel() : openPanel()"
        @keydown="onTriggerKeydown"
      >
        <span
          class="ds-select__value"
          :class="{ 'ds-select__placeholder': selectedOptions.length === 0 }"
        >
          {{
            selectedOptions.length > 0
              ? translate('ds.select.selectedCount', { count: selectedOptions.length })
              : props.placeholder
          }}
        </span>
        <component :is="icon('chevronDown')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>

      <div class="ds-tags">
        <span v-for="option in selectedOptions" :key="option.value" class="ds-tag">
          {{ option.label }}
          <button
            type="button"
            class="ds-tag__remove"
            :aria-label="translate('ds.select.removeTag', { value: option.label })"
            @click="removeValue(option.value)"
          >
            <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
          </button>
        </span>
      </div>

      <div
        v-if="open"
        :id="`${fieldId}-listbox`"
        class="ds-select__panel"
        role="listbox"
        aria-multiselectable="true"
        tabindex="-1"
        @keydown="onPanelKeydown"
      >
        <button
          v-for="(option, index) in props.options"
          :key="option.value"
          type="button"
          class="ds-menu__item"
          role="option"
          :aria-selected="props.modelValue.includes(option.value) ? 'true' : 'false'"
          :disabled="option.disabled"
          @mouseenter="activeIndex = index"
          @click="toggleValue(option.value)"
        >
          <span class="ds-menu__check" aria-hidden="true">
            <component
              :is="icon('check')"
              v-if="props.modelValue.includes(option.value)"
              :size="ICON_SIZES.sm"
            />
          </span>
          <span>{{ option.label }}</span>
        </button>
      </div>
    </div>
  </DsField>
</template>
