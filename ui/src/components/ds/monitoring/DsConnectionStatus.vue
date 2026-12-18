<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, type IconName } from '@/icons/registry'
import { formatAbsoluteTooltip, formatRelativeTime } from '@/utils/time'

import DsAlert from '../feedback/DsAlert.vue'
import type { ConnectionState, FunctionalState } from '../types'

const props = withDefaults(
  defineProps<{
    status: ConnectionState
    attempts?: { current: number; max: number }
    lastDataAt?: string
  }>(),
  { lastDataAt: '' },
)

const mapping: Record<
  ConnectionState,
  {
    state: FunctionalState
    glyph: IconName
    key: 'ds.connection.connected' | 'ds.connection.disconnected' | 'ds.connection.reconnecting'
  }
> = {
  connected: { state: 'completed', glyph: 'plugConnected', key: 'ds.connection.connected' },
  disconnected: { state: 'failed', glyph: 'plugDisconnected', key: 'ds.connection.disconnected' },
  reconnecting: { state: 'pending', glyph: 'refresh', key: 'ds.connection.reconnecting' },
}

const current = computed(() => mapping[props.status])
const label = computed(() => translate(current.value.key))
const stale = computed(() => props.status === 'disconnected')
const freshness = computed(() => (props.lastDataAt ? formatRelativeTime(props.lastDataAt) : ''))
const attemptText = computed(() =>
  props.status === 'reconnecting' && props.attempts
    ? translate('ds.connection.attempt', {
        current: props.attempts.current,
        max: props.attempts.max,
      })
    : '',
)
</script>

<template>
  <div class="ds-connection-stack">
    <span
      class="ds-connection"
      role="status"
      aria-live="polite"
      :data-status="props.status"
      :style="{
        '--orbit-color-state-dot': `var(--orbit-color-state-${current.state}-dot)`,
        '--orbit-color-state-text': `var(--orbit-color-state-${current.state}-text)`,
      }"
    >
      <span class="ds-live__dot" aria-hidden="true" />
      <component :is="icon(current.glyph)" :size="ICON_SIZES.sm" aria-hidden="true" />
      <span>{{ label }}</span>
      <span v-if="attemptText" class="ds-connection__attempt">{{ attemptText }}</span>
      <span
        v-if="freshness"
        class="ds-connection__attempt"
        :title="formatAbsoluteTooltip(props.lastDataAt)"
      >
        {{ translate('ds.connection.stale', { when: freshness }) }}
      </span>
    </span>
    <!-- CONN-002: data stays visible, staleness is announced, never erased. -->
    <DsAlert
      v-if="stale"
      level="info"
      :title="translate('ds.connection.disconnected')"
      :description="
        translate('ds.connection.stale', { when: freshness || translate('ds.time.justNow') })
      "
    />
  </div>
</template>
