<script setup lang="ts">
import { icon, ICON_SIZES } from '@/icons/registry'
import { formatAbsoluteTooltip, formatRelativeTime } from '@/utils/time'

import { STATE_GLYPHS, stateDotVar, stateTextVar } from '../status'
import type { TimelineItem } from '../types'

const props = withDefaults(
  defineProps<{
    items: TimelineItem[]
    orientation?: 'vertical' | 'horizontal'
    compact?: boolean
  }>(),
  { orientation: 'vertical', compact: false },
)
</script>

<template>
  <ol
    class="ds-timeline"
    :class="{ 'ds-timeline--horizontal': props.orientation === 'horizontal' }"
  >
    <li
      v-for="item in props.items"
      :key="item.id"
      class="ds-timeline__item"
      :style="{
        '--orbit-color-state-dot': stateDotVar(item.state),
        '--orbit-color-state-text': stateTextVar(item.state),
      }"
    >
      <span class="ds-timeline__rail" aria-hidden="true">
        <span class="ds-timeline__node">
          <component
            :is="icon(STATE_GLYPHS[item.state])"
            class="ds-timeline__node-glyph"
            :size="ICON_SIZES.sm"
          />
        </span>
      </span>
      <span class="ds-timeline__body">
        <span class="ds-timeline__label">{{ item.label }}</span>
        <span
          v-if="item.time && !props.compact"
          class="ds-timeline__time"
          :title="formatAbsoluteTooltip(item.time)"
        >
          {{ formatRelativeTime(item.time) }}
        </span>
        <span v-if="item.meta" class="ds-timeline__time ds-timeline__meta">{{ item.meta }}</span>
      </span>
    </li>
  </ol>
</template>
