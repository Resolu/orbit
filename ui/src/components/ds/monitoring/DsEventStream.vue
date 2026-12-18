<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'

import { useScrollViewport } from '@/composables/useScrollViewport'
import { useVirtualList } from '@/composables/useVirtualList'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { formatAbsoluteTooltip, formatRelativeTime } from '@/utils/time'

import { DS_BEHAVIOUR } from '../constants'
import DsButton from '../buttons/DsButton.vue'
import DsEmptyState from '../data/DsEmptyState.vue'
import DsLiveActivity from './DsLiveActivity.vue'
import DsConnectionStatus from './DsConnectionStatus.vue'
import DsSelect from '../forms/DsSelect.vue'
import type { ConnectionState, SelectOption, StreamEvent } from '../types'

const props = withDefaults(
  defineProps<{
    events: StreamEvent[]
    connection?: ConnectionState
    lastDataAt?: string
  }>(),
  { connection: 'connected', lastDataAt: '' },
)
const emit = defineEmits<{ paused: [value: boolean] }>()

const viewport = ref<HTMLElement | null>(null)
const paused = ref(false)
const rendered = ref<StreamEvent[]>([...props.events])
const queued = ref<StreamEvent[]>([])
const filter = ref('all')
const autoFollow = ref(true)
const rowHeight = 28
const { scrollTop, viewportHeight, onScroll } = useScrollViewport(viewport, 320)
let flushTimer: ReturnType<typeof setTimeout> | null = null
let processed = props.events.length

const typeOptions = computed<SelectOption[]>(() => {
  const types = [...new Set(props.events.map((event) => event.type))]
  return [
    { value: 'all', label: translate('ds.eventStream.allTypes') },
    ...types.map((type) => ({ value: type, label: type })),
  ]
})

const filtered = computed(() =>
  filter.value === 'all'
    ? rendered.value
    : rendered.value.filter((event) => event.type === filter.value),
)
const virtual = useVirtualList({
  itemCount: computed(() => filtered.value.length),
  rowHeight: computed(() => rowHeight),
  viewportHeight,
  scrollTop,
  threshold: 500,
})
const visible = computed(() =>
  filtered.value.slice(virtual.start.value, virtual.end.value).map((event, index) => ({
    event,
    index: virtual.start.value + index,
  })),
)

function flush(): void {
  if (queued.value.length === 0) return
  rendered.value = [...rendered.value, ...queued.value]
  queued.value = []
  if (autoFollow.value) scrollToLatest()
}

/** STREAM-002: rendering is batched every 100 ms, independent of source rate. */
function scheduleFlush(): void {
  if (paused.value) return
  if (flushTimer !== null) return
  flushTimer = setTimeout(() => {
    flushTimer = null
    flush()
  }, DS_BEHAVIOUR.streamBatchMs)
}

watch(
  () => props.events,
  (events) => {
    if (events.length < processed) {
      rendered.value = [...events]
      queued.value = []
      processed = events.length
      return
    }
    const incoming = events.slice(processed)
    processed = events.length
    if (incoming.length === 0) return
    queued.value = [...queued.value, ...incoming]
    scheduleFlush()
  },
)

function togglePause(): void {
  paused.value = !paused.value
  emit('paused', paused.value)
  if (!paused.value) flush()
}

function scrollToLatest(): void {
  autoFollow.value = true
  void nextTick(() => {
    if (viewport.value) viewport.value.scrollTop = viewport.value.scrollHeight
  })
}

function onViewportScroll(): void {
  onScroll()
  const node = viewport.value
  if (!node) return
  autoFollow.value = node.scrollHeight - node.scrollTop - node.clientHeight <= 24
}

onUnmounted(() => {
  if (flushTimer !== null) clearTimeout(flushTimer)
})
</script>

<template>
  <section class="ds-event-stream">
    <div class="ds-event-stream__toolbar">
      <DsLiveActivity :active="!paused" :paused="paused" @toggle="togglePause" />
      <DsConnectionStatus :status="props.connection" :last-data-at="props.lastDataAt" />
      <span v-if="queued.length > 0" class="ds-connection__attempt">
        {{ translate('ds.eventStream.pending', { count: queued.length }) }}
      </span>
      <span class="ds-connection__attempt">{{
        translate('ds.eventStream.rate', { count: rendered.length })
      }}</span>
      <div class="ds-event-stream__filter">
        <DsSelect
          v-model="filter"
          :label="translate('ds.eventStream.filter')"
          :options="typeOptions"
          size="sm"
        />
      </div>
      <DsButton v-if="!autoFollow" size="sm" variant="ghost" @click="scrollToLatest">
        <template #icon><component :is="icon('arrowDown')" :size="ICON_SIZES.sm" /></template>
        {{ translate('ds.feed.resume') }}
      </DsButton>
    </div>

    <div ref="viewport" class="ds-event-stream__list" @scroll="onViewportScroll">
      <DsEmptyState
        v-if="filtered.length === 0"
        :title="translate('ds.eventStream.empty')"
        :description="translate('ds.eventStream.emptyDescription')"
      />
      <template v-else>
        <div
          v-if="virtual.active.value"
          aria-hidden="true"
          :style="{ height: `${virtual.offsetY.value}px` }"
        />
        <div
          v-for="{ event, index } in visible"
          :key="event.id"
          class="ds-event-stream__item"
          :data-event-index="index"
        >
          <span class="ds-event-stream__type">{{ event.type }}</span>
          <span class="ds-feed__text">{{ event.message }}</span>
          <span class="ds-event-stream__time" :title="formatAbsoluteTooltip(event.time)">
            {{ formatRelativeTime(event.time) }}
          </span>
        </div>
        <div
          v-if="virtual.active.value"
          aria-hidden="true"
          :style="{
            height: `${virtual.totalHeight.value - virtual.offsetY.value - (virtual.end.value - virtual.start.value) * rowHeight}px`,
          }"
        />
      </template>
    </div>
  </section>
</template>
