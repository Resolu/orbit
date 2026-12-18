<script setup lang="ts">
/**
 * Monitoring category (ui 14 §2, ui 11): the v1 configuration schema has no
 * monitoring setting (interval, thresholds, alert policy). Rather than a fake
 * form, the page states the limitation and points at the future owner.
 */
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import SettingMeta from './SettingMeta.vue'
import { translate } from '@/i18n'
</script>

<template>
  <div class="settings-section" data-section="monitoring">
    <h2 class="settings-section__title">{{ translate('settings.monitoring.title') }}</h2>
    <p class="settings-section__description">{{ translate('settings.monitoring.description') }}</p>

    <DsEmptyState
      :title="translate('settings.monitoring.unavailable.title')"
      :description="translate('settings.monitoring.unavailable.description')"
      icon="monitoring"
    />
    <SettingMeta
      :description="translate('settings.monitoring.unavailable.detail')"
      doc="documentation/architecture/16-monitoring-and-errors.md §3"
    />
  </div>
</template>

<style scoped>
.settings-section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}
.settings-section__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
}
.settings-section__description {
  margin: 0;
  color: var(--orbit-color-text-secondary);
}
</style>
