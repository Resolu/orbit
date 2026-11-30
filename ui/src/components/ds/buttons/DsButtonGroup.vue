<script setup lang="ts">
import { translate } from '@/i18n'

const props = withDefaults(defineProps<{ label?: string }>(), { label: '' })
</script>

<template>
  <div class="ds-button-group" role="group" :aria-label="props.label || translate('ds.menu.label')">
    <slot />
  </div>
</template>
