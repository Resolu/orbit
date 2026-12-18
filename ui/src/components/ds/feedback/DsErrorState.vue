<script setup lang="ts">
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

import DsButton from '../buttons/DsButton.vue'

const props = withDefaults(
  defineProps<{ title?: string; description?: string; retryLabel?: string; retry?: boolean }>(),
  {
    title: '',
    description: '',
    retryLabel: '',
    retry: true,
  },
)
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="ds-state" role="alert">
    <span class="ds-state__icon" aria-hidden="true">
      <component :is="icon('error')" :size="ICON_SIZES.xl" />
    </span>
    <span class="ds-state__title">{{ props.title || translate('ds.error.title') }}</span>
    <span class="ds-state__description">
      {{ props.description || translate('ds.error.description') }}
    </span>
    <!-- Optional canonical error detail (code, request id) from the caller. -->
    <span v-if="$slots.detail" class="ds-state__detail"><slot name="detail" /></span>
    <DsButton v-if="props.retry" variant="secondary" @click="emit('retry')">
      {{ props.retryLabel || translate('ds.error.retry') }}
    </DsButton>
  </div>
</template>
