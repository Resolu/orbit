<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { useScrollViewport } from '@/composables/useScrollViewport'
import { useVirtualList } from '@/composables/useVirtualList'
import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'

import DsEmptyState from '../data/DsEmptyState.vue'
import DsSkeleton from '../data/DsSkeleton.vue'
import { DENSITY_ROW_HEIGHTS } from '../density'
import type { DataListItem, Density } from '../types'

const props = withDefaults(
  defineProps<{
    label: string
    items: DataListItem[]
    density?: Density
    selectable?: boolean
    modelValue?: string[]
    loading?: boolean
    maxHeight?: string
  }>(),
  {
    density: 'default',
    selectable: false,
    modelValue: () => [],
    loading: false,
    maxHeight: 'calc(var(--orbit-space-16) * 7)',
  },
)
const emit = defineEmits<{
  'update:modelValue': [value: string[]]
  select: [item: DataListItem]
}>()

const viewport = ref<HTMLElement | null>(null)
const activeIndex = ref(0)
const rowHeight = computed(() => DENSITY_ROW_HEIGHTS[props.density])
const { scrollTop, viewportHeight, onScroll } = useScrollViewport(viewport, 320)
const virtual = useVirtualList({
  itemCount: computed(() => props.items.length),
  rowHeight,
  viewportHeight,
  scrollTop,
  threshold: 200,
})
const visible = computed(() =>
  props.items.slice(virtual.start.value, virtual.end.value).map((item, index) => ({
    item,
    index: virtual.start.value + index,
  })),
)
const selected = computed(() => new Set(props.modelValue))

function choose(item: DataListItem): void {
  if (!props.selectable) return
  const next = new Set(props.modelValue)
  if (next.has(item.id)) next.delete(item.id)
  else next.add(item.id)
  emit('update:modelValue', [...next])
  emit('select', item)
}

function focusAt(index: number): void {
  activeIndex.value = Math.max(0, Math.min(props.items.length - 1, index))
  void nextTick(() =>
    viewport.value?.querySelector<HTMLElement>(`[data-item-index="${activeIndex.value}"]`)?.focus(),
  )
}

function onKeydown(event: KeyboardEvent, item: DataListItem, index: number): void {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    focusAt(index + 1)
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    focusAt(index - 1)
  } else if (event.key === 'Home') {
    event.preventDefault()
    focusAt(0)
  } else if (event.key === 'End') {
    event.preventDefault()
    focusAt(props.items.length - 1)
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    choose(item)
  }
}
</script>

<template>
  <div
    ref="viewport"
    class="ds-dlist"
    :style="{ maxHeight: props.maxHeight }"
    :aria-label="props.label"
    role="listbox"
    :aria-multiselectable="props.selectable ? 'true' : undefined"
    @scroll="onScroll"
  >
    <div v-if="props.loading" class="ds-state ds-state--loading" role="status" aria-live="polite">
      <DsSkeleton v-for="index in 5" :key="index" variant="text" width="100%" />
      <span class="ds-visually-hidden">{{ translate('ds.loading.title') }}</span>
    </div>
    <DsEmptyState v-else-if="props.items.length === 0" :title="translate('ds.common.noResults')" />
    <template v-else>
      <div
        v-if="virtual.active.value"
        aria-hidden="true"
        :style="{ height: `${virtual.offsetY.value}px` }"
      />
      <button
        v-for="{ item, index } in visible"
        :key="item.id"
        type="button"
        class="ds-dlist__row"
        :class="{
          'ds-dlist__row--interactive': props.selectable,
          'ds-dlist__row--selected': selected.has(item.id),
        }"
        role="option"
        :aria-selected="selected.has(item.id) ? 'true' : 'false'"
        :data-item-index="index"
        :tabindex="index === activeIndex ? 0 : -1"
        @click="choose(item)"
        @keydown="onKeydown($event, item, index)"
      >
        <component
          :is="icon(item.icon as IconName)"
          v-if="item.icon"
          :size="ICON_SIZES.md"
          aria-hidden="true"
        />
        <span class="ds-dlist__body">
          <span class="ds-dlist__title">{{ item.title }}</span>
          <span v-if="item.meta" class="ds-dlist__meta">{{ item.meta }}</span>
        </span>
      </button>
    </template>
  </div>
</template>
