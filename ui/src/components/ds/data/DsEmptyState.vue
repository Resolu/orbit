<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon as iconFor, ICON_SIZES, type IconName } from '@/icons/registry'

import DsButton from '../buttons/DsButton.vue'

const props = withDefaults(
  defineProps<{
    title?: string
    description?: string
    icon?: IconName
    actionLabel?: string
    primaryAction?: boolean
  }>(),
  { title: '', description: '', icon: 'info', actionLabel: '', primaryAction: false },
)
const emit = defineEmits<{ action: [] }>()

const heading = computed(() => props.title || translate('ds.empty.defaultTitle'))
const description = computed(() => props.description || translate('ds.empty.defaultDescription'))
</script>

<template>
  <div class="ds-empty" aria-live="polite">
    <!-- COMP-EMPTY-001..003: icon, title, short description, at most one action. -->
    <span class="ds-empty__icon" aria-hidden="true">
      <component :is="iconFor(props.icon)" :size="ICON_SIZES.xl" />
    </span>
    <span class="ds-empty__title">{{ heading }}</span>
    <span class="ds-empty__description">{{ description }}</span>
    <DsButton
      v-if="props.actionLabel"
      :variant="props.primaryAction ? 'primary' : 'secondary'"
      @click="emit('action')"
    >
      {{ props.actionLabel }}
    </DsButton>
  </div>
</template>
