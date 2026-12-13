<script setup lang="ts">
/**
 * CUI-902 inconsistency banner: a manifest/registrations discrepancy of the
 * API surfaces is shown **above** the routes table with the plugin and the
 * surface in cause, plus a link to the plugin detail. A Core-refused
 * collision never becomes a table line.
 */
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'
import type { ApiInconsistency } from '@/types/api-gateway'

const props = defineProps<{ items: readonly ApiInconsistency[] }>()
const emit = defineEmits<{ navigate: [path: string] }>()
</script>

<template>
  <div v-if="props.items.length > 0" class="api-inconsistency" data-testid="api-inconsistency">
    <DsAlert
      v-for="item in props.items"
      :key="`${item.pluginId}:${item.surfaceRef}:${item.kind}`"
      level="error"
      :title="translate('api.inconsistency.title', { plugin: item.pluginName })"
    >
      <p class="api-inconsistency__body">
        {{
          item.kind === 'missing'
            ? translate('api.inconsistency.missing', { route: item.surfaceRef })
            : translate('api.inconsistency.undeclared', { route: item.surfaceRef })
        }}
      </p>
      <DsButton
        variant="secondary"
        size="sm"
        @click="emit('navigate', `/plugins/${encodeURIComponent(item.pluginId)}`)"
      >
        {{ translate('api.inconsistency.action') }}
      </DsButton>
    </DsAlert>
  </div>
</template>

<style scoped>
.api-inconsistency {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.api-inconsistency__body {
  margin: 0 0 var(--orbit-space-2);
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-sm-size);
}
</style>
