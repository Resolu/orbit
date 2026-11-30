<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'

import DsTooltip from '../data/DsTooltip.vue'
import DsButton from './DsButton.vue'
import type { ButtonVariant, ControlSize } from '../types'

const props = withDefaults(
  defineProps<{
    label: string
    variant?: Extract<ButtonVariant, 'secondary' | 'ghost' | 'danger'>
    size?: ControlSize
    disabled?: boolean
    loading?: boolean
    selected?: boolean
    showTooltip?: boolean
  }>(),
  {
    variant: 'ghost',
    size: 'md',
    disabled: false,
    loading: false,
    selected: false,
    showTooltip: true,
  },
)

const emit = defineEmits<{ click: [event: MouseEvent] }>()
const tooltipLabel = computed(() => props.label || translate('ds.common.moreActions'))
</script>

<template>
  <DsTooltip v-if="props.showTooltip" v-slot="{ tooltipId }" :label="tooltipLabel">
    <DsButton
      class="ds-icon-button"
      :class="{ 'ds-icon-button--selected': props.selected }"
      :variant="props.variant"
      :size="props.size"
      :disabled="props.disabled"
      :loading="props.loading"
      :aria-label="tooltipLabel"
      :aria-describedby="tooltipId"
      :aria-pressed="props.selected ? 'true' : undefined"
      @click="emit('click', $event)"
    >
      <template #icon><slot /></template>
    </DsButton>
  </DsTooltip>

  <DsButton
    v-else
    class="ds-icon-button"
    :class="{ 'ds-icon-button--selected': props.selected }"
    :variant="props.variant"
    :size="props.size"
    :disabled="props.disabled"
    :loading="props.loading"
    :aria-label="tooltipLabel"
    :aria-pressed="props.selected ? 'true' : undefined"
    @click="emit('click', $event)"
  >
    <template #icon><slot /></template>
  </DsButton>
</template>
