<script setup lang="ts">
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'

const props = withDefaults(defineProps<{ title?: string; description?: string }>(), {
  title: '',
  description: '',
})
</script>

<template>
  <div class="ds-state ds-state--success" role="status" aria-live="polite">
    <span class="ds-state__icon" aria-hidden="true">
      <component :is="icon('success')" :size="ICON_SIZES.xl" />
    </span>
    <span class="ds-state__title">{{ props.title || translate('ds.success.title') }}</span>
    <span v-if="props.description" class="ds-state__description">{{ props.description }}</span>
  </div>
</template>
