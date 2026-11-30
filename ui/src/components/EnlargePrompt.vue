<script setup lang="ts">
import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
</script>

<template>
  <!-- LAYOUT-018 / DEC-T12: invite instead of a broken layout below 1024 × 720. -->
  <main class="enlarge-prompt">
    <component :is="icon('enlarge')" :size="ICON_SIZES.xl" aria-hidden="true" />
    <h1 class="enlarge-prompt__title">{{ translate('prompt.title') }}</h1>
    <p class="enlarge-prompt__description">{{ translate('prompt.description') }}</p>
  </main>
</template>

<style scoped>
.enlarge-prompt {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--orbit-space-4);
  width: 100%;
  height: 100%;
  padding: var(--orbit-space-6);
  color: var(--orbit-color-text-secondary);
  background-color: var(--orbit-color-background-primary);
  text-align: center;
}

.enlarge-prompt__title {
  margin: 0;
  color: var(--orbit-color-text-primary);
  font-size: var(--orbit-type-title-xl-size);
  line-height: var(--orbit-type-title-xl-line-height);
  font-weight: var(--orbit-type-title-xl-weight);
}

.enlarge-prompt__description {
  max-width: var(--orbit-layout-content-max);
  margin: 0;
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
}
</style>
