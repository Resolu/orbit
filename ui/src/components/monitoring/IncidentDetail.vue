<script setup lang="ts">
/**
 * Expanded detail of one incident (CUI-1101).
 *
 * The cause is the structured one recorded by the HealthMonitor: kind,
 * readable message and JSON observations. A raw stack is never rendered
 * (ERR-003) — the Core already sanitises it and the projection drops any
 * stack-shaped detail. An automatic disable exposes its recovery actions
 * (CUI-1102): re-activation (confirmed, admin API) and the policy link.
 */
import { computed } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import { translate } from '@/i18n'
import type { IncidentView } from '@/services/monitoring'
import type { KeyValueItem } from '@/components/ds/types'

const props = withDefaults(
  defineProps<{
    incident: IncidentView
    reactivating?: boolean
    reactivateFailed?: boolean
  }>(),
  { reactivating: false, reactivateFailed: false },
)

const emit = defineEmits<{
  close: []
  viewPlugin: [pluginId: string]
  viewLogs: [pluginId: string]
  reactivate: [pluginId: string]
  adjustPolicy: [pluginId: string]
}>()

const rows = computed<KeyValueItem[]>(() => {
  const items: KeyValueItem[] = [
    {
      label: translate('monitoring.detail.incidentId'),
      value: props.incident.id,
      mono: true,
      copyable: true,
    },
    {
      label: translate('monitoring.detail.timestamp'),
      value: props.incident.absoluteTime,
      mono: true,
    },
    {
      label: translate('monitoring.detail.kind'),
      value: translate(props.incident.kindLabelKey),
      mono: true,
    },
    {
      label: translate('monitoring.detail.action'),
      value: translate(props.incident.actionLabelKey),
    },
  ]
  if (props.incident.result !== null) {
    items.push({ label: translate('monitoring.detail.result'), value: props.incident.result })
  }
  if (props.incident.invocationId !== null) {
    items.push({
      label: translate('monitoring.detail.invocationId'),
      value: props.incident.invocationId,
      mono: true,
      copyable: true,
    })
  }
  for (const row of props.incident.detailRows) {
    items.push({ label: translate(row.labelKey), value: row.value, mono: true })
  }
  return items
})
</script>

<template>
  <section
    :id="`incident-detail-${props.incident.id}`"
    class="incident-detail"
    :data-incident-detail="props.incident.id"
    :aria-label="translate('monitoring.detail.title')"
  >
    <header class="incident-detail__header">
      <h3 class="incident-detail__title">{{ translate('monitoring.detail.title') }}</h3>
      <DsBadge
        variant="status"
        :state="props.incident.severityState"
        :label="translate(props.incident.severityLabelKey)"
      />
      <DsButton variant="ghost" size="sm" @click="emit('close')">
        {{ translate('monitoring.detail.close') }}
      </DsButton>
    </header>

    <p class="incident-detail__cause" data-incident-cause>
      <strong>{{ translate('monitoring.detail.cause') }}</strong>
      {{ props.incident.cause }}
    </p>

    <DsKeyValueList :items="rows" />

    <div class="incident-detail__actions">
      <DsButton
        v-if="props.incident.pluginLink !== null"
        variant="secondary"
        size="sm"
        @click="emit('viewPlugin', props.incident.source)"
      >
        {{ translate('monitoring.row.viewPlugin') }}
      </DsButton>
      <DsButton
        v-if="!props.incident.sourceIsCore"
        variant="secondary"
        size="sm"
        @click="emit('viewLogs', props.incident.source)"
      >
        {{ translate('monitoring.row.viewLogs') }}
      </DsButton>

      <template v-if="props.incident.autoDisabled && !props.incident.sourceIsCore">
        <DsButton
          variant="primary"
          size="sm"
          :loading="props.reactivating"
          @click="emit('reactivate', props.incident.source)"
        >
          {{ translate('monitoring.autoDisabled.reactivate') }}
        </DsButton>
        <DsButton variant="secondary" size="sm" @click="emit('adjustPolicy', props.incident.source)">
          {{ translate('monitoring.autoDisabled.adjustPolicy') }}
        </DsButton>
      </template>
    </div>

    <p v-if="props.reactivateFailed" class="incident-detail__error" role="alert">
      {{ translate('monitoring.autoDisabled.reactivateFailed') }}
    </p>
  </section>
</template>

<style scoped>
.incident-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-3);
  background-color: var(--orbit-color-background-inset);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
}

.incident-detail__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.incident-detail__title {
  margin: 0;
  font-size: var(--orbit-type-title-sm-size);
  font-weight: var(--orbit-type-title-sm-weight);
}

.incident-detail__header > :last-child {
  margin-left: auto;
}

.incident-detail__cause {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.incident-detail__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
}

.incident-detail__error {
  margin: 0;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-feedback-error-fg);
}
</style>
