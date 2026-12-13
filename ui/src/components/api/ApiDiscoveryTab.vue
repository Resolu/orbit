<script setup lang="ts">
/**
 * « Découverte » tab (ui 09 §5, ARCH-004/CUI-904).
 *
 * Links to the aggregated specification, the inventory and the per-plugin
 * documents of 07-01. The explicit reminder « L'inventaire est public —
 * l'invocation reste autorisée par grant » is a real statement, not a
 * decoration: it stays exact whatever the OQ-05 decision on principals.
 */
import { computed } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import { translate } from '@/i18n'
import type { ApiInventoryPlugin } from '@/types/api-gateway'

const props = defineProps<{ plugins: readonly ApiInventoryPlugin[] }>()

const AGGREGATED = '/api/core/openapi.json'
const INVENTORY = '/api/plugins'

const pluginLinks = computed(() =>
  props.plugins.map((plugin) => ({
    pluginId: plugin.plugin_id,
    name: plugin.name ?? plugin.plugin_id,
    url: `/api/plugins/${encodeURIComponent(plugin.plugin_id)}/openapi.json`,
  })),
)
</script>

<template>
  <section class="api-discovery" data-testid="api-discovery">
    <DsAlert level="info" :title="translate('api.discovery.publicTitle')">
      {{ translate('api.discovery.publicReminder') }}
    </DsAlert>

    <div class="api-discovery__group">
      <h2 class="api-discovery__title">{{ translate('api.discovery.endpoints') }}</h2>
      <ul class="api-discovery__links">
        <li>
          <span class="api-discovery__label">{{ translate('api.discovery.aggregated') }}</span>
          <a class="api-discovery__link" :href="AGGREGATED" target="_blank" rel="noopener">
            {{ AGGREGATED }}
          </a>
        </li>
        <li>
          <span class="api-discovery__label">{{ translate('api.discovery.inventory') }}</span>
          <a class="api-discovery__link" :href="INVENTORY" target="_blank" rel="noopener">
            {{ INVENTORY }}
          </a>
        </li>
      </ul>
    </div>

    <div class="api-discovery__group">
      <h2 class="api-discovery__title">{{ translate('api.discovery.perPlugin') }}</h2>
      <p v-if="pluginLinks.length === 0" class="api-discovery__hint">
        {{ translate('api.discovery.noPlugin') }}
      </p>
      <ul v-else class="api-discovery__links">
        <li v-for="link in pluginLinks" :key="link.pluginId">
          <span class="api-discovery__label">{{ link.name }}</span>
          <a class="api-discovery__link" :href="link.url" target="_blank" rel="noopener">
            {{ link.url }}
          </a>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.api-discovery {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.api-discovery__group {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.api-discovery__title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  text-transform: uppercase;
  color: var(--orbit-color-text-muted);
}

.api-discovery__links {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.api-discovery__links li {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-half);
}

.api-discovery__label {
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.api-discovery__link {
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-md-size);
  color: var(--orbit-color-accent-primary);
  overflow-wrap: anywhere;
}

.api-discovery__hint {
  margin: 0;
  color: var(--orbit-color-text-muted);
}
</style>
