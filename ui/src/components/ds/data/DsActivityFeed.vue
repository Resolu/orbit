<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import { formatAbsoluteTooltip, formatRelativeTime } from '@/utils/time'

import DsEmptyState from './DsEmptyState.vue'
import type { FeedItem } from '../types'

const props = withDefaults(defineProps<{ items: FeedItem[]; label?: string }>(), { label: '' })
const emit = defineEmits<{ activate: [item: FeedItem] }>()

const list = ref<HTMLElement | null>(null)
const autoFollow = ref(true)
const pending = ref(0)

function nearBottom(): boolean {
  const node = list.value
  if (!node) return true
  // 24 px tolerance: candidate token `scroll.followThreshold`.
  return node.scrollHeight - node.scrollTop - node.clientHeight <= 24
}

function scrollToLatest(): void {
  autoFollow.value = true
  pending.value = 0
  void nextTick(() => {
    if (list.value) list.value.scrollTop = list.value.scrollHeight
  })
}

function onScroll(): void {
  autoFollow.value = nearBottom()
  if (autoFollow.value) pending.value = 0
}

watch(
  () => props.items.length,
  (length, previous) => {
    if (length <= previous) return
    if (autoFollow.value) scrollToLatest()
    else pending.value += length - previous
  },
)
</script>

<template>
  <div class="ds-feed">
    <ol
      ref="list"
      class="ds-feed__list"
      :aria-label="props.label || translate('ds.feed.label')"
      @scroll="onScroll"
    >
      <DsEmptyState
        v-if="props.items.length === 0"
        :title="translate('ds.feed.empty')"
        :description="translate('ds.feed.emptyDescription')"
      />
      <li v-for="item in props.items" :key="item.id" class="ds-feed__item">
        <span aria-hidden="true">
          <component :is="icon('activity')" :size="ICON_SIZES.md" />
        </span>
        <span class="ds-feed__body">
          <span class="ds-feed__text">
            <a
              v-if="item.link"
              class="ds-feed__link"
              :href="item.link"
              @click="emit('activate', item)"
              >{{ item.text }}</a
            >
            <template v-else>{{ item.text }}</template>
          </span>
          <span class="ds-feed__time" :title="formatAbsoluteTooltip(item.time)">
            {{ formatRelativeTime(item.time) }}
          </span>
        </span>
      </li>
    </ol>
    <button v-if="pending > 0" type="button" class="ds-feed__indicator" @click="scrollToLatest">
      <component :is="icon('arrowDown')" :size="ICON_SIZES.sm" aria-hidden="true" />
      {{ translate('ds.feed.newItems', { count: pending }) }}
    </button>
  </div>
</template>
