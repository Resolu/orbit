<script setup lang="ts">
import { computed, ref } from 'vue'

import { DENSITY_ROW_HEIGHTS } from '../density'
import { useScrollViewport } from '@/composables/useScrollViewport'
import { useVirtualList } from '@/composables/useVirtualList'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import DsCheckbox from '../forms/DsCheckbox.vue'
import DsEmptyState from '../data/DsEmptyState.vue'
import DsSkeleton from '../data/DsSkeleton.vue'
import DsAlert from '../feedback/DsAlert.vue'
import type { Density, TableColumn } from '../types'

const props = withDefaults(
  defineProps<{
    label: string
    columns: TableColumn[]
    rows: Record<string, unknown>[]
    rowKey?: string
    density?: Density
    selectable?: boolean
    modelValue?: string[]
    sortKey?: string | null
    sortDirection?: 'asc' | 'desc' | null
    loading?: boolean
    partialError?: string
    maxHeight?: string
    virtualize?: boolean
  }>(),
  {
    rowKey: 'id',
    density: 'default',
    selectable: false,
    modelValue: () => [],
    sortKey: null,
    sortDirection: null,
    loading: false,
    partialError: '',
    maxHeight: 'calc(var(--orbit-space-16) * 7)',
    virtualize: true,
  },
)
const emit = defineEmits<{
  'update:modelValue': [value: string[]]
  'update:sortKey': [value: string | null]
  'update:sortDirection': [value: 'asc' | 'desc' | null]
  select: [row: Record<string, unknown>]
  sort: [payload: { key: string | null; direction: 'asc' | 'desc' | null }]
  rowAction: [row: Record<string, unknown>]
}>()

const viewport = ref<HTMLElement | null>(null)
const internalSortKey = ref<string | null>(props.sortKey)
const internalSortDirection = ref<'asc' | 'desc' | null>(props.sortDirection)
const anchorIndex = ref<number | null>(null)

const rowHeight = computed(() => DENSITY_ROW_HEIGHTS[props.density] ?? DENSITY_ROW_HEIGHTS.default)
const { scrollTop, viewportHeight, onScroll } = useScrollViewport(viewport, 320)

function rowId(row: Record<string, unknown>, index: number): string {
  const value = row[props.rowKey]
  return value === undefined || value === null ? String(index) : String(value)
}

const sortedRows = computed(() => {
  const key = internalSortKey.value
  const direction = internalSortDirection.value
  if (!key || !direction) return props.rows
  const factor = direction === 'asc' ? 1 : -1
  return [...props.rows].sort((left, right) => {
    const a = left[key]
    const b = right[key]
    if (typeof a === 'number' && typeof b === 'number') return (a - b) * factor
    return String(a ?? '').localeCompare(String(b ?? '')) * factor
  })
})

const virtual = useVirtualList({
  itemCount: computed(() => sortedRows.value.length),
  rowHeight,
  viewportHeight,
  scrollTop,
  threshold: 200,
  enabled: computed(() => props.virtualize),
})

const visibleRows = computed(() =>
  sortedRows.value.slice(virtual.start.value, virtual.end.value).map((row, index) => ({
    row,
    index: virtual.start.value + index,
  })),
)

const selected = computed(() => new Set(props.modelValue))
const allSelected = computed(
  () =>
    props.rows.length > 0 &&
    props.rows.every((row, index) => selected.value.has(rowId(row, index))),
)
const someSelected = computed(() => props.modelValue.length > 0 && !allSelected.value)

function toggleAll(): void {
  if (allSelected.value) {
    emit('update:modelValue', [])
    return
  }
  emit(
    'update:modelValue',
    props.rows.map((row, index) => rowId(row, index)),
  )
}

function toggleRow(row: Record<string, unknown>, index: number): void {
  const id = rowId(row, index)
  const next = new Set(props.modelValue)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  emit('update:modelValue', [...next])
  emit('select', row)
}

function onRowClick(row: Record<string, unknown>, index: number, event: MouseEvent): void {
  if (!props.selectable) return
  const id = rowId(row, index)
  const next = new Set(props.modelValue)
  if (event.shiftKey && anchorIndex.value !== null) {
    const [from, to] = [Math.min(anchorIndex.value, index), Math.max(anchorIndex.value, index)]
    for (let current = from; current <= to; current += 1) {
      const entry = sortedRows.value[current]
      if (entry) next.add(rowId(entry, current))
    }
  } else if (event.ctrlKey || event.metaKey) {
    if (next.has(id)) next.delete(id)
    else next.add(id)
  } else {
    next.clear()
    next.add(id)
  }
  anchorIndex.value = index
  emit('update:modelValue', [...next])
  emit('select', row)
}

function onRowKeydown(row: Record<string, unknown>, index: number, event: KeyboardEvent): void {
  if (!props.selectable) return
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    onRowClick(row, index, event as unknown as MouseEvent)
  }
}

function cycleSort(column: TableColumn): void {
  if (!column.sortable) return
  let direction: 'asc' | 'desc' | null
  if (internalSortKey.value !== column.key) direction = 'asc'
  else if (internalSortDirection.value === 'asc') direction = 'desc'
  else if (internalSortDirection.value === 'desc') direction = null
  else direction = 'asc'

  internalSortKey.value = direction === null ? null : column.key
  internalSortDirection.value = direction
  emit('update:sortKey', internalSortKey.value)
  emit('update:sortDirection', direction)
  emit('sort', { key: internalSortKey.value, direction })
}

function sortGlyph(column: TableColumn): 'arrowUp' | 'arrowDown' | 'arrowUpDown' {
  if (internalSortKey.value !== column.key) return 'arrowUpDown'
  return internalSortDirection.value === 'asc' ? 'arrowUp' : 'arrowDown'
}

function sortLabel(column: TableColumn): string {
  return translate(
    internalSortKey.value === column.key && internalSortDirection.value === 'asc'
      ? 'ds.table.sortDesc'
      : 'ds.table.sortAsc',
  )
}

function cellValue(row: Record<string, unknown>, column: TableColumn): string {
  const value = row[column.key]
  return value === undefined || value === null ? '—' : String(value)
}

const columnCount = computed(() => props.columns.length + (props.selectable ? 1 : 0))
</script>

<template>
  <div class="ds-table-wrapper">
    <DsAlert
      v-if="props.partialError"
      class="ds-table-wrapper__banner"
      level="warning"
      :title="translate('ds.table.partial')"
      :description="props.partialError"
    />

    <div v-if="props.loading" class="ds-state ds-state--loading" role="status" aria-live="polite">
      <DsSkeleton v-for="index in 5" :key="index" variant="text" width="100%" />
      <span class="ds-visually-hidden">{{ translate('ds.loading.title') }}</span>
    </div>

    <DsEmptyState
      v-else-if="props.rows.length === 0"
      :title="translate('ds.table.empty')"
      :description="translate('ds.table.emptyDescription')"
    />

    <div
      v-else
      ref="viewport"
      class="ds-table__viewport"
      :style="{ maxHeight: props.maxHeight }"
      @scroll="onScroll"
    >
      <table
        class="ds-table"
        :data-density="props.density"
        :data-virtualized="virtual.active.value ? 'true' : 'false'"
        :aria-label="props.label || undefined"
        :aria-rowcount="sortedRows.length"
      >
        <thead class="ds-table__head">
          <tr>
            <th v-if="props.selectable" class="ds-table__header-cell" scope="col">
              <DsCheckbox
                :label="translate('ds.table.rows', { count: props.rows.length })"
                :model-value="allSelected"
                :indeterminate="someSelected"
                @update:model-value="toggleAll"
              />
            </th>
            <th
              v-for="column in props.columns"
              :key="column.key"
              class="ds-table__header-cell"
              :class="{ 'ds-table__header-cell--number': column.align === 'right' }"
              scope="col"
              :style="column.width ? { width: column.width } : undefined"
              :aria-sort="
                internalSortKey === column.key
                  ? internalSortDirection === 'asc'
                    ? 'ascending'
                    : 'descending'
                  : undefined
              "
            >
              <button
                v-if="column.sortable"
                type="button"
                class="ds-table__sort"
                :aria-label="`${column.label} — ${sortLabel(column)}`"
                @click="cycleSort(column)"
              >
                {{ column.label }}
                <component :is="icon(sortGlyph(column))" :size="ICON_SIZES.sm" aria-hidden="true" />
              </button>
              <template v-else>{{ column.label }}</template>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="virtual.active.value" class="ds-table__spacer" aria-hidden="true">
            <td :colspan="columnCount" :style="{ height: `${virtual.offsetY.value}px` }" />
          </tr>
          <tr
            v-for="{ row, index } in visibleRows"
            :key="rowId(row, index)"
            class="ds-table__row"
            :class="{ 'ds-table__row--selected': selected.has(rowId(row, index)) }"
            :tabindex="props.selectable ? 0 : -1"
            :aria-selected="selected.has(rowId(row, index)) ? 'true' : undefined"
            :data-row-id="rowId(row, index)"
            @click="onRowClick(row, index, $event)"
            @keydown="onRowKeydown(row, index, $event)"
          >
            <td v-if="props.selectable" class="ds-table__cell" @click.stop>
              <DsCheckbox
                :label="translate('ds.table.selectRow', { index: index + 1 })"
                hide-label
                :model-value="selected.has(rowId(row, index))"
                @update:model-value="toggleRow(row, index)"
              />
            </td>
            <td
              v-for="column in props.columns"
              :key="column.key"
              class="ds-table__cell"
              :class="{
                'ds-table__cell--number': column.align === 'right',
                'ds-table__cell--mono': column.mono,
                'ds-table__cell--secondary': column.priority === 'secondary',
              }"
              :title="cellValue(row, column)"
            >
              <slot
                :name="`cell-${column.key}`"
                :row="row"
                :column="column"
                :value="row[column.key]"
              >
                {{ cellValue(row, column) }}
              </slot>
            </td>
          </tr>
          <tr v-if="virtual.active.value" class="ds-table__spacer" aria-hidden="true">
            <td
              :colspan="columnCount"
              :style="{
                height: `${virtual.totalHeight.value - virtual.offsetY.value - (virtual.end.value - virtual.start.value) * rowHeight}px`,
              }"
            />
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
