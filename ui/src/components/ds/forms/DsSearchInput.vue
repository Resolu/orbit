<script setup lang="ts">
import { computed, onUnmounted, ref, useId, watch } from 'vue'

import { DS_BEHAVIOUR } from '../constants'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string
    id?: string
    placeholder?: string
    disabled?: boolean
    /** Number of matching results; announced through aria-live (COMP-SEARCH-002). */
    resultCount?: number | null
    debounceMs?: number
  }>(),
  {
    placeholder: '',
    disabled: false,
    resultCount: null,
    debounceMs: DS_BEHAVIOUR.searchDebounceMs,
  },
)
const emit = defineEmits<{
  'update:modelValue': [value: string]
  search: [value: string]
  submit: [value: string]
}>()

const autoId = useId()
const inputId = props.id || `ds-search-${autoId}`
const input = ref<HTMLInputElement | null>(null)
const local = ref(props.modelValue)
let timer: ReturnType<typeof setTimeout> | null = null

watch(
  () => props.modelValue,
  (value) => {
    if (value !== local.value) local.value = value
  },
)

function clearTimer(): void {
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

/** COMP-SEARCH-001: filtering happens after a 300 ms debounce. */
function onInput(event: Event): void {
  local.value = (event.target as HTMLInputElement).value
  emit('update:modelValue', local.value)
  clearTimer()
  timer = setTimeout(() => emit('search', local.value), props.debounceMs)
}

function clear(): void {
  local.value = ''
  clearTimer()
  emit('update:modelValue', '')
  emit('search', '')
  input.value?.focus()
}

const announcement = computed(() =>
  props.resultCount === null ? '' : translate('ds.search.results', { count: props.resultCount }),
)

onUnmounted(clearTimer)
</script>

<template>
  <div class="ds-field">
    <label class="ds-field__label" :for="inputId">{{ props.label }}</label>
    <div class="ds-input-group ds-input-group--clear">
      <span class="ds-input-group__icon" aria-hidden="true">
        <component :is="icon('search')" :size="ICON_SIZES.sm" />
      </span>
      <input
        :id="inputId"
        ref="input"
        class="ds-input"
        type="search"
        :value="local"
        :placeholder="props.placeholder || undefined"
        :disabled="props.disabled"
        @input="onInput"
        @keydown.enter.prevent="emit('submit', local)"
        @keydown.esc="local ? clear() : undefined"
      />
      <button
        v-if="local"
        type="button"
        class="ds-input-group__action"
        :aria-label="translate('ds.search.clear')"
        @click="clear"
      >
        <component :is="icon('close')" :size="ICON_SIZES.sm" aria-hidden="true" />
      </button>
    </div>
    <span class="ds-visually-hidden" role="status" aria-live="polite">{{ announcement }}</span>
  </div>
</template>
