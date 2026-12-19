<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import DsField from './DsField.vue'
import type { ControlSize, SelectOption } from '../types'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string | null
    options: SelectOption[]
    id?: string
    placeholder?: string
    required?: boolean
    disabled?: boolean
    error?: string
    hint?: string
    description?: string
    size?: ControlSize
  }>(),
  {
    placeholder: '',
    required: false,
    disabled: false,
    error: '',
    hint: '',
    description: '',
    size: 'md',
  },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const autoId = useId()
const selectId = computed(() => props.id || `ds-select-${autoId}`)
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const searchInput = ref<HTMLInputElement | null>(null)
const open = ref(false)
const query = ref('')
const activeIndex = ref(0)

const selected = computed(() => props.options.find((option) => option.value === props.modelValue))
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  if (!term) return props.options
  return props.options.filter((option) => option.label.toLowerCase().includes(term))
})
const withSearch = computed(() => props.options.length > 10)

watch(open, (value) => {
  if (!value) {
    query.value = ''
    return
  }
  const selectedIndex = filtered.value.findIndex((option) => option.value === props.modelValue)
  activeIndex.value = Math.max(0, selectedIndex)
  if (withSearch.value) {
    void nextTick(() => searchInput.value?.focus())
  }
})

function openPanel(): void {
  if (props.disabled) return
  open.value = true
}

function closePanel(restoreFocus = true): void {
  open.value = false
  if (restoreFocus) void nextTick(() => trigger.value?.focus())
}

function choose(option: SelectOption): void {
  if (option.disabled) return
  emit('update:modelValue', option.value)
  closePanel()
}

function move(delta: number): void {
  const options = filtered.value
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
    if (!open.value) {
      openPanel()
      return
    }
    move(event.key === 'ArrowDown' ? 1 : -1)
    return
  }
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (!open.value) {
      openPanel()
      return
    }
    const option = filtered.value[activeIndex.value]
    if (option) choose(option)
  }
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    closePanel()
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
    activeIndex.value = Math.max(0, filtered.value.length - 1)
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const option = filtered.value[activeIndex.value]
    if (option) choose(option)
  }
}

function onDocumentPointer(event: MouseEvent): void {
  if (!open.value) return
  // The select may live inside a Shadow DOM (plugin views): the retargeted
  // `event.target` is then the shadow host, so use the composed path.
  const path = event.composedPath?.() ?? []
  if (root.value !== null && path.includes(root.value)) return
  closePanel(false)
}

useEscapeLayer(open, () => closePanel())
onMounted(() => document.addEventListener('mousedown', onDocumentPointer, true))
onUnmounted(() => document.removeEventListener('mousedown', onDocumentPointer, true))
</script>

<template>
  <DsField
    :id="selectId"
    v-slot="{ describedBy, invalid }"
    :label="props.label"
    :required="props.required"
    :error="props.error"
    :hint="props.hint"
    :description="props.description"
  >
    <div ref="root" class="ds-select">
      <button
        :id="selectId"
        ref="trigger"
        type="button"
        class="ds-select__trigger"
        :class="`ds-select__trigger--${props.size}`"
        :disabled="props.disabled"
        role="combobox"
        aria-haspopup="listbox"
        :aria-expanded="open ? 'true' : 'false'"
        :aria-controls="`${selectId}-listbox`"
        :aria-invalid="invalid ? 'true' : undefined"
        :aria-describedby="describedBy"
        :aria-required="props.required ? 'true' : undefined"
        @click="open ? closePanel() : openPanel()"
        @keydown="onTriggerKeydown"
      >
        <span class="ds-select__value" :class="{ 'ds-select__placeholder': !selected }">
          {{ selected?.label ?? props.placeholder }}
        </span>
        <component :is="icon('chevronDown')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>

      <div
        v-if="open"
        :id="`${selectId}-listbox`"
        class="ds-select__panel"
        role="listbox"
        tabindex="-1"
        @keydown="onPanelKeydown"
      >
        <div v-if="withSearch" class="ds-select__search">
          <input
            ref="searchInput"
            v-model="query"
            class="ds-input ds-input--sm"
            type="search"
            :aria-label="translate('ds.common.search')"
            @input="activeIndex = 0"
          />
        </div>
        <button
          v-for="(option, index) in filtered"
          :id="`${selectId}-option-${index}`"
          :key="option.value"
          type="button"
          class="ds-menu__item"
          role="option"
          :aria-selected="option.value === props.modelValue ? 'true' : 'false'"
          :disabled="option.disabled"
          :data-active="index === activeIndex ? 'true' : undefined"
          @mouseenter="activeIndex = index"
          @click="choose(option)"
        >
          <span class="ds-menu__check" aria-hidden="true">
            <component
              :is="icon('check')"
              v-if="option.value === props.modelValue"
              :size="ICON_SIZES.sm"
            />
          </span>
          <span>{{ option.label }}</span>
        </button>
        <span v-if="filtered.length === 0" class="ds-field__hint">
          {{ translate('ds.select.noOptions') }}
        </span>
      </div>
    </div>
  </DsField>
</template>
