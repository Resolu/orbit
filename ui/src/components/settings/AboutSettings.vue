<script setup lang="ts">
/**
 * About category (ui 14 §2): identity, versions and the honest v1 mentions.
 * No repository URL, licence or credits metadata is configured in the
 * repository today — the page says so instead of inventing values.
 */
import { computed } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { translate } from '@/i18n'
import { useSettingsStore } from '@/stores/settings'

const settings = useSettingsStore()

const versions = computed<KeyValueItem[]>(() => {
  const info = settings.systemInfo
  if (info === null) return []
  return [
    { label: translate('settings.about.coreVersion'), value: info.core_version, mono: true },
    { label: translate('settings.about.sdkVersion'), value: info.sdk_version, mono: true },
  ]
})
</script>

<template>
  <div class="settings-section" data-section="about">
    <h2 class="settings-section__title">{{ translate('settings.about.title') }}</h2>

    <DsPanel>
      <div class="settings-about__identity">
        <div class="settings-about__name">
          <span class="settings-about__product">{{ translate('settings.about.product') }}</span>
          <DsBadge :label="translate('settings.about.badge')" variant="accent" />
        </div>
        <p class="settings-about__description">{{ translate('settings.about.description') }}</p>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.about.versions.title')">
      <DsKeyValueList v-if="versions.length > 0" :items="versions" />
      <p v-else class="settings-section__muted">{{ translate('settings.about.versions.loading') }}</p>
    </DsPanel>

    <DsPanel :title="translate('settings.about.links.title')">
      <div class="settings-about__links">
        <div class="settings-about__link">
          <span class="settings-about__link-label">
            {{ translate('settings.about.documentation.label') }}
          </span>
          <code>README.md · documentation/ui/14-settings.md</code>
        </div>
        <div class="settings-about__link">
          <span class="settings-about__link-label">
            {{ translate('settings.about.repository.label') }}
          </span>
          <span class="settings-section__muted">
            {{ translate('settings.about.repository.unconfigured') }}
          </span>
        </div>
        <div class="settings-about__link">
          <span class="settings-about__link-label">
            {{ translate('settings.about.license.label') }}
          </span>
          <span class="settings-section__muted">
            {{ translate('settings.about.license.unspecified') }}
          </span>
        </div>
      </div>
    </DsPanel>

    <DsPanel :title="translate('settings.about.credits.title')">
      <ul class="settings-about__credits">
        <li>{{ translate('settings.about.credits.core') }}</li>
        <li>{{ translate('settings.about.credits.ui') }}</li>
        <li>{{ translate('settings.about.credits.notice') }}</li>
      </ul>
    </DsPanel>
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
.settings-section__muted {
  margin: 0;
  color: var(--orbit-color-text-muted);
}
.settings-about__identity {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.settings-about__name {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-3);
}
.settings-about__product {
  font-size: var(--orbit-type-title-md-size);
  font-weight: var(--orbit-font-weight-semibold);
}
.settings-about__description {
  margin: 0;
  color: var(--orbit-color-text-secondary);
}
.settings-about__links {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
.settings-about__link {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}
.settings-about__link-label {
  font-size: var(--orbit-type-label-size);
  color: var(--orbit-color-text-secondary);
}
.settings-about__link code {
  font-family: var(--orbit-font-mono);
}
.settings-about__credits {
  margin: 0;
  padding-left: var(--orbit-space-4);
  color: var(--orbit-color-text-secondary);
}
</style>
