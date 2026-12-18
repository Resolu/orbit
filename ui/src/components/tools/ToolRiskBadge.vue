<script setup lang="ts">
/**
 * Tool risk badge (prompt 06-03, ui 06 §2, CUI-601): the risk of one tool
 * rendered through the feedback triad (COLOR-STATE-*) **plus** a
 * descriptive tooltip — never the colour alone — and the mandatory
 * `triangle-alert` glyph for `dangerous` (TOOL-002).
 */
import { computed } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { icon, ICON_SIZES } from '@/icons/registry'
import { riskUiState } from '@/services/tools'
import { translate } from '@/i18n'

const props = defineProps<{
  risk: 'safe' | 'effectful' | 'dangerous' | null
}>()

const label = computed(() => {
  if (props.risk === 'safe') return translate('tools.risk.safe')
  if (props.risk === 'effectful') return translate('tools.risk.effectful')
  if (props.risk === 'dangerous') return translate('tools.risk.dangerous')
  return translate('tools.risk.unknown')
})

const tooltip = computed(() => {
  if (props.risk === 'safe') return translate('tools.risk.tooltip.safe')
  if (props.risk === 'effectful') return translate('tools.risk.tooltip.effectful')
  if (props.risk === 'dangerous') return translate('tools.risk.tooltip.dangerous')
  return translate('tools.risk.tooltip.unknown')
})

const state = computed(() => riskUiState(props.risk))
const isDangerous = computed(() => props.risk === 'dangerous')
</script>

<template>
  <DsTooltip :label="tooltip">
    <DsBadge :label="label" variant="status" :state="state" data-testid="tool-risk-badge">
      <template #icon>
        <span v-if="isDangerous" class="tool-risk__glyph" aria-hidden="true">
          <component :is="icon('warning')" :size="ICON_SIZES.sm" />
        </span>
      </template>
      <span v-if="isDangerous" class="ds-visually-hidden">{{ tooltip }}</span>
    </DsBadge>
  </DsTooltip>
</template>

<style scoped>
.tool-risk__glyph {
  display: inline-flex;
  align-items: center;
}
</style>
