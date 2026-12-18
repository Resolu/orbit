<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'

import { useScrollViewport } from '@/composables/useScrollViewport'
import { useVirtualList } from '@/composables/useVirtualList'
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { copyText } from '@/services/clipboard'
import { useToastStore } from '@/stores/toasts'
import { TOKENS } from '@/tokens/generated'

import { DS_BEHAVIOUR } from '../constants'
import DsButton from '../buttons/DsButton.vue'
import DsSearchInput from '../forms/DsSearchInput.vue'
import DsSelect from '../forms/DsSelect.vue'
import type { LogLevel, LogLine, SelectOption } from '../types'

const props = withDefaults(
  defineProps<{
    lines: LogLine[]
    title?: string
    maxLines?: number
    height?: string
    autoScroll?: boolean
    /** Hide the built-in toolbar when the host page provides its own (04-10). */
    hideToolbar?: boolean
    /** External search term (used when toolbar is hidden). */
    searchTerm?: string
    /** Highlight/select a line id (04-10 detail panel). */
    selectedId?: string | number | null
  }>(),
  {
    title: '',
    maxLines: DS_BEHAVIOUR.logMaxLines,
    height: 'calc(var(--orbit-space-16) * 6)',
    autoScroll: true,
    hideToolbar: false,
    searchTerm: '',
    selectedId: null,
  },
)

const emit = defineEmits<{
  select: [line: LogLine]
}>()

const toasts = useToastStore()
const viewport = ref<HTMLElement | null>(null)
const search = ref('')
const debounced = ref('')
const level = ref<string>('all')
const autoFollow = ref(props.autoScroll)
const pending = ref(0)
const activeMatch = ref(0)
let debounceTimer: ReturnType<typeof setTimeout> | null = null

const effectiveSearch = computed(() => (props.hideToolbar ? props.searchTerm : search.value))

const levelOptions = computed<SelectOption[]>(() => [
  { value: 'all', label: translate('ds.log.level.all') },
  { value: 'error', label: translate('ds.log.levels.error') },
  { value: 'warn', label: translate('ds.log.levels.warn') },
  { value: 'info', label: translate('ds.log.levels.info') },
  { value: 'debug', label: translate('ds.log.levels.debug') },
  { value: 'trace', label: translate('ds.log.levels.trace') },
])

const rowHeight = computed(() => Number.parseInt(TOKENS['type.mono.md.lineHeight'], 10))
const { scrollTop, viewportHeight, onScroll } = useScrollViewport(viewport, 320)

const bounded = computed(() =>
  props.lines.length > props.maxLines ? props.lines.slice(-props.maxLines) : props.lines,
)
const trimmed = computed(() => Math.max(0, props.lines.length - props.maxLines))

const filtered = computed(() => {
  const term = debounced.value.trim().toLowerCase()
  return bounded.value.filter((line) => {
    if (level.value !== 'all' && line.level !== level.value) return false
    if (!term) return true
    return line.message.toLowerCase().includes(term) || line.time.toLowerCase().includes(term)
  })
})

const matchCount = computed(() => {
  const term = debounced.value.trim().toLowerCase()
  if (!term) return 0
  return filtered.value.filter((line) => line.message.toLowerCase().includes(term)).length
})

const virtual = useVirtualList({
  itemCount: computed(() => filtered.value.length),
  rowHeight,
  viewportHeight,
  scrollTop,
  threshold: DS_BEHAVIOUR.logVirtualizeThreshold,
})
const visible = computed(() =>
  filtered.value.slice(virtual.start.value, virtual.end.value).map((line, index) => ({
    line,
    index: virtual.start.value + index,
  })),
)

watch(effectiveSearch, (value) => {
  if (debounceTimer !== null) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    debounced.value = value
    activeMatch.value = 0
    scrollToLatest()
  }, DS_BEHAVIOUR.searchDebounceMs)
}, { immediate: true })

watch(
  () => props.autoScroll,
  (value) => {
    autoFollow.value = value
    if (value) scrollToLatest()
  },
)

watch(
  () => props.lines.length,
  (length, previous) => {
    if (length <= previous) {
      if (length < previous) pending.value = 0
      return
    }
    if (autoFollow.value) scrollToLatest()
    else pending.value += length - previous
  },
)

function scrollToLatest(): void {
  autoFollow.value = true
  pending.value = 0
  void nextTick(() => {
    if (viewport.value) viewport.value.scrollTop = viewport.value.scrollHeight
  })
}

function onViewportScroll(): void {
  onScroll()
  const node = viewport.value
  if (!node) return
  const atBottom = node.scrollHeight - node.scrollTop - node.clientHeight <= 24
  autoFollow.value = atBottom
  if (atBottom) pending.value = 0
}

function toggleFollow(): void {
  if (autoFollow.value) {
    autoFollow.value = false
  } else {
    scrollToLatest()
  }
}

function nextMatch(): void {
  if (matchCount.value === 0) return
  activeMatch.value = (activeMatch.value + 1) % matchCount.value
}

function displayTime(time: string): string {
  const parsed = new Date(time)
  return Number.isNaN(parsed.getTime()) ? time : parsed.toISOString().slice(11, 23)
}

/** LOG-002: explicit textual prefix, colour is only a reinforcement. */
function levelLabel(value: LogLevel): string {
  return value.toUpperCase()
}

function segments(message: string): { text: string; match: boolean }[] {
  const term = debounced.value.trim()
  if (!term) return [{ text: message, match: false }]
  const parts: { text: string; match: boolean }[] = []
  const lowered = message.toLowerCase()
  const needle = term.toLowerCase()
  let cursor = 0
  let index = lowered.indexOf(needle)
  while (index !== -1) {
    if (index > cursor) parts.push({ text: message.slice(cursor, index), match: false })
    parts.push({ text: message.slice(index, index + term.length), match: true })
    cursor = index + term.length
    index = lowered.indexOf(needle, cursor)
  }
  if (cursor < message.length) parts.push({ text: message.slice(cursor), match: false })
  return parts
}

async function copySelection(): Promise<void> {
  const selected = window.getSelection?.()?.toString() ?? ''
  const payload =
    selected ||
    filtered.value
      .map((line) => `${line.time} ${levelLabel(line.level)} ${line.message}`)
      .join('\n')
  const copied = await copyText(payload)
  toasts.show({
    level: copied ? 'success' : 'error',
    title: copied ? translate('ds.common.copied') : '',
    message: copied ? translate('ds.log.copy') : translate('ds.common.unavailable'),
  })
}

onUnmounted(() => {
  if (debounceTimer !== null) clearTimeout(debounceTimer)
})
</script>

<template>
  <section class="ds-log" :aria-label="props.title || translate('ds.log.title')">
    <div v-if="!props.hideToolbar" class="ds-log__toolbar">
      <div class="ds-log__search">
        <DsSearchInput
          v-model="search"
          :label="translate('ds.log.search')"
          :result-count="matchCount"
          @submit="nextMatch"
        />
      </div>
      <DsSelect
        v-model="level"
        :label="translate('ds.log.filterLevel')"
        :options="levelOptions"
        size="sm"
      />
      <DsButton
        size="sm"
        variant="ghost"
        :aria-pressed="autoFollow ? 'true' : 'false'"
        @click="toggleFollow"
      >
        <template #icon>
          <component :is="icon(autoFollow ? 'pause' : 'play')" :size="ICON_SIZES.sm" />
        </template>
        {{ translate('ds.log.autoScroll') }}
      </DsButton>
      <DsButton size="sm" variant="ghost" @click="copySelection">
        <template #icon><component :is="icon('copy')" :size="ICON_SIZES.sm" /></template>
        {{ translate('ds.log.copy') }}
      </DsButton>
    </div>

    <div
      ref="viewport"
      class="ds-log__viewport"
      :style="{ height: props.height }"
      @scroll="onViewportScroll"
    >
      <ol class="ds-log__lines" role="log" :aria-label="props.title || translate('ds.log.title')">
        <li v-if="filtered.length === 0" class="ds-log__line">
          {{
            debounced || level !== 'all' ? translate('ds.log.noMatch') : translate('ds.log.noLines')
          }}
        </li>
        <li
          v-if="virtual.active.value"
          aria-hidden="true"
          :style="{ height: `${virtual.offsetY.value}px` }"
        />
        <li
          v-for="{ line, index } in visible"
          :key="line.id ?? index"
          class="ds-log__line"
          :class="{ 'ds-log__line--selected': props.selectedId != null && line.id === props.selectedId }"
          :data-level="line.level"
          :data-line-index="index"
          tabindex="0"
          @click="emit('select', line)"
          @keydown.enter.prevent="emit('select', line)"
        >
          <span class="ds-log__time" :title="line.time">{{ displayTime(line.time) }}</span>
          <span class="ds-log__level">{{ levelLabel(line.level) }}</span>
          <span class="ds-log__message">
            <template v-for="(part, partIndex) in segments(line.message)" :key="partIndex">
              <mark v-if="part.match" class="ds-log__match">{{ part.text }}</mark>
              <template v-else>{{ part.text }}</template>
            </template>
          </span>
        </li>
        <li
          v-if="virtual.active.value"
          aria-hidden="true"
          :style="{
            height: `${virtual.totalHeight.value - virtual.offsetY.value - (virtual.end.value - virtual.start.value) * rowHeight}px`,
          }"
        />
      </ol>
    </div>

    <div class="ds-log__footer">
      <span>
        {{ translate('ds.common.olderLinesTrimmed', { count: trimmed }) }}
        <template v-if="matchCount > 0"
          >— {{ translate('ds.log.matches', { count: matchCount }) }}</template
        >
      </span>
      <button
        v-if="!autoFollow && pending > 0"
        type="button"
        class="ds-log__return"
        @click="scrollToLatest"
      >
        {{ translate('ds.log.newLines', { count: pending }) }}
      </button>
    </div>
  </section>
</template>
