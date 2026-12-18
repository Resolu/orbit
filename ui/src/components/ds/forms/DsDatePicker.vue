<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import DsField from './DsField.vue'

const props = withDefaults(
  defineProps<{
    label: string
    modelValue: string | null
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
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const autoId = useId()
const fieldId = computed(() => props.id || `ds-date-${autoId}`)
const root = ref<HTMLElement | null>(null)
const input = ref<HTMLInputElement | null>(null)
const open = ref(false)
const today = new Date()
const viewYear = ref(today.getUTCFullYear())
const viewMonth = ref(today.getUTCMonth())
const focused = ref<Date>(
  new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())),
)

const monthFormatter = new Intl.DateTimeFormat(undefined, {
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
})
const weekdayFormatter = new Intl.DateTimeFormat(undefined, { weekday: 'short', timeZone: 'UTC' })

function iso(date: Date): string {
  return date.toISOString().slice(0, 10)
}

const displayValue = computed(() => props.modelValue ?? '')

function parse(value: string | null): Date {
  if (value) {
    const parsed = new Date(`${value}T00:00:00.000Z`)
    if (!Number.isNaN(parsed.getTime())) return parsed
  }
  return new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()))
}

watch(open, (value) => {
  if (!value) return
  const base = parse(props.modelValue)
  focused.value = base
  viewYear.value = base.getUTCFullYear()
  viewMonth.value = base.getUTCMonth()
  void nextTick(() =>
    root.value?.querySelector<HTMLButtonElement>('[data-focused="true"]')?.focus(),
  )
})

const days = computed(() => {
  const first = new Date(Date.UTC(viewYear.value, viewMonth.value, 1))
  const offset = (first.getUTCDay() + 6) % 7
  const start = new Date(Date.UTC(viewYear.value, viewMonth.value, 1 - offset))
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(start.getTime())
    date.setUTCDate(start.getUTCDate() + index)
    return date
  })
})

const weekdays = computed(() =>
  Array.from({ length: 7 }, (_, index) => {
    const date = new Date(Date.UTC(2024, 0, 1 + index))
    return weekdayFormatter.format(date)
  }),
)

function openPanel(): void {
  if (!props.disabled) open.value = true
}

function closePanel(): void {
  open.value = false
  void nextTick(() => input.value?.focus())
}

function select(date: Date): void {
  emit('update:modelValue', iso(date))
  closePanel()
}

function shiftDays(delta: number): void {
  const next = new Date(focused.value.getTime())
  next.setUTCDate(next.getUTCDate() + delta)
  focused.value = next
  viewYear.value = next.getUTCFullYear()
  viewMonth.value = next.getUTCMonth()
  void nextTick(() =>
    root.value?.querySelector<HTMLButtonElement>('[data-focused="true"]')?.focus(),
  )
}

function shiftMonths(delta: number): void {
  const next = new Date(Date.UTC(viewYear.value, viewMonth.value + delta, 1))
  viewYear.value = next.getUTCFullYear()
  viewMonth.value = next.getUTCMonth()
}

/** DATE-002: arrows day by day, Enter selects, Escape closes and restores focus. */
function onPanelKeydown(event: KeyboardEvent): void {
  switch (event.key) {
    case 'ArrowLeft':
      event.preventDefault()
      shiftDays(-1)
      break
    case 'ArrowRight':
      event.preventDefault()
      shiftDays(1)
      break
    case 'ArrowUp':
      event.preventDefault()
      shiftDays(-7)
      break
    case 'ArrowDown':
      event.preventDefault()
      shiftDays(7)
      break
    case 'PageUp':
      event.preventDefault()
      shiftMonths(-1)
      break
    case 'PageDown':
      event.preventDefault()
      shiftMonths(1)
      break
    case 'Home':
      event.preventDefault()
      shiftDays(-((focused.value.getUTCDay() + 6) % 7))
      break
    case 'End':
      event.preventDefault()
      shiftDays(6 - ((focused.value.getUTCDay() + 6) % 7))
      break
    case 'Enter':
      event.preventDefault()
      select(focused.value)
      break
    default:
      break
  }
}

function isSameDay(left: Date, right: Date): boolean {
  return iso(left) === iso(right)
}

function onDocumentPointer(event: MouseEvent): void {
  if (!open.value) return
  if (root.value?.contains(event.target as Node)) return
  open.value = false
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
    <div ref="root" class="ds-date-picker">
      <div class="ds-input-group">
        <input
          :id="fieldId"
          ref="input"
          class="ds-input ds-input--mono"
          type="text"
          readonly
          role="combobox"
          aria-haspopup="dialog"
          :aria-expanded="open ? 'true' : 'false'"
          :value="displayValue"
          :placeholder="props.placeholder || undefined"
          :disabled="props.disabled"
          :required="props.required"
          :aria-invalid="invalid ? 'true' : undefined"
          :aria-describedby="describedBy"
          @click="openPanel"
          @keydown.enter.prevent="openPanel"
          @keydown.arrow-down.prevent="openPanel"
        />
        <button
          type="button"
          class="ds-input-group__action"
          :aria-label="translate('ds.date.open')"
          :disabled="props.disabled"
          @click="openPanel"
        >
          <component :is="icon('calendar')" :size="ICON_SIZES.sm" aria-hidden="true" />
        </button>
      </div>

      <div
        v-if="open"
        class="ds-calendar"
        role="dialog"
        :aria-label="translate('ds.date.open')"
        @keydown="onPanelKeydown"
      >
        <div class="ds-calendar__header">
          <button
            type="button"
            class="ds-input-group__action ds-calendar__nav"
            :aria-label="translate('ds.date.previousMonth')"
            @click="shiftMonths(-1)"
          >
            <component :is="icon('chevronLeft')" :size="ICON_SIZES.sm" aria-hidden="true" />
          </button>
          <span class="ds-calendar__month" aria-live="polite">
            {{ monthFormatter.format(new Date(Date.UTC(viewYear, viewMonth, 1))) }}
          </span>
          <button
            type="button"
            class="ds-input-group__action ds-calendar__nav"
            :aria-label="translate('ds.date.nextMonth')"
            @click="shiftMonths(1)"
          >
            <component :is="icon('chevronRight')" :size="ICON_SIZES.sm" aria-hidden="true" />
          </button>
        </div>
        <div class="ds-calendar__grid" role="grid">
          <span v-for="day in weekdays" :key="day" class="ds-calendar__weekday" role="columnheader">
            {{ day }}
          </span>
          <button
            v-for="date in days"
            :key="iso(date)"
            type="button"
            class="ds-calendar__day"
            :class="{
              'ds-calendar__day--muted': date.getUTCMonth() !== viewMonth,
              'ds-calendar__day--selected': props.modelValue === iso(date),
            }"
            role="gridcell"
            :data-focused="isSameDay(date, focused) ? 'true' : undefined"
            :aria-selected="props.modelValue === iso(date) ? 'true' : 'false'"
            :aria-label="translate('ds.date.select', { date: iso(date) })"
            :tabindex="isSameDay(date, focused) ? 0 : -1"
            @click="select(date)"
          >
            {{ date.getUTCDate() }}
          </button>
        </div>
      </div>
    </div>
  </DsField>
</template>
