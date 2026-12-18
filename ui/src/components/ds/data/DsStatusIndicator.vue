<script setup lang="ts">
import { computed } from 'vue'

import { icon, ICON_SIZES } from '@/icons/registry'

import {
  STATE_GLYPHS,
  stateAccessibleLabel,
  stateDotVar,
  stateLabel,
  stateTextVar,
} from '../status'
import type { FunctionalState } from '../types'

const props = withDefaults(
  defineProps<{
    state: FunctionalState
    /** Object name exposed through the accessible name "<object>: <state>". */
    object?: string
    /** Compact mode keeps the glyph and hides the visible label (never the semantics). */
    compact?: boolean
    /** Optional explicit label overriding the canonical one. */
    label?: string
  }>(),
  { object: '', compact: false, label: '' },
)

const text = computed(() => props.label || stateLabel(props.state))
const accessible = computed(() => stateAccessibleLabel(props.state, props.object || undefined))
const style = computed(() => ({
  '--orbit-color-state-dot': stateDotVar(props.state),
  '--orbit-color-state-text': stateTextVar(props.state),
}))
const pulsing = computed(() => props.state === 'running' || props.state === 'pending')
</script>

<template>
  <span
    class="ds-status"
    :class="{ 'ds-status--pulse': pulsing, 'ds-status--compact': props.compact }"
    :style="style"
    :data-state="props.state"
    role="status"
    :aria-label="accessible"
  >
    <span class="ds-status__dot" aria-hidden="true" />
    <component
      :is="icon(STATE_GLYPHS[props.state])"
      class="ds-status__glyph"
      :size="ICON_SIZES.sm"
      aria-hidden="true"
    />
    <span v-if="!props.compact" class="ds-status__label">{{ text }}</span>
    <span v-else class="ds-visually-hidden">{{ text }}</span>
  </span>
</template>
