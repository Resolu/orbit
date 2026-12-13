<script setup lang="ts">
/**
 * CUI-1403 — every setting carries a short description, its schema default and
 * a "Learn more" pointer to the relevant architecture document. CUI-1404 — the
 * settings that affect the whole system carry an explicit badge.
 *
 * The documentation is shipped in the repository, not served by the Core: the
 * pointer renders the local path as text, never a fake link.
 */
import DsBadge from '@/components/ds/data/DsBadge.vue'
import { translate } from '@/i18n'

const props = withDefaults(
  defineProps<{
    description?: string
    defaultValue?: string | number | boolean
    doc?: string
    systemImpact?: boolean
  }>(),
  { description: '', doc: '', systemImpact: false },
)
</script>

<template>
  <div class="setting-meta">
    <p v-if="props.description" class="setting-meta__description">{{ props.description }}</p>
    <p class="setting-meta__line">
      <span v-if="props.defaultValue !== undefined" class="setting-meta__default">
        {{ translate('settings.meta.default') }}
        <code>{{ String(props.defaultValue) }}</code>
      </span>
      <span v-if="props.doc" class="setting-meta__doc">
        {{ translate('settings.meta.learnMore') }}
        <code>{{ props.doc }}</code>
      </span>
    </p>
    <DsBadge
      v-if="props.systemImpact"
      :label="translate('settings.meta.systemImpact')"
      variant="accent"
      :truncate="false"
    />
  </div>
</template>

<style scoped>
.setting-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--orbit-space-1);
  margin-top: var(--orbit-space-1);
}
.setting-meta__description {
  margin: 0;
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-caption-size);
}
.setting-meta__line {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-3);
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-caption-size);
}
.setting-meta__default code,
.setting-meta__doc code {
  font-family: var(--orbit-font-mono);
  color: var(--orbit-color-text-secondary);
}
</style>
