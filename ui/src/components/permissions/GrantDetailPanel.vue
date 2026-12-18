<script setup lang="ts">
/**
 * Grant detail side panel (prompt 05-04 task 2, ui 08 §3).
 *
 * Consumer and provider linked to the plugin detail, the capability linked
 * to `/capabilities` (CUI-106), the state rendered per CUI-801
 * (``suspended`` → offline + explanation, ``revoked`` → cancelled +
 * revocation timestamp — never removed), the reason, the recent
 * authorization events of the grant, and the **Revoke** action (danger
 * button at the end of the zone, UX-009) behind a confirmation naming the
 * consumer + capability with the explicit immediate-effect mention
 * (CUI-802/PERM-005).
 */
import { computed, ref } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import type { KeyValueItem } from '@/components/ds/types'
import { translate } from '@/i18n'
import { formatRelativeTime } from '@/utils/time'
import { grantAuditTrail, grantStateTimestamp, grantStateView } from '@/services/permissions'
import type { AuditEntry, Grant } from '@/types/core-api'

const props = withDefaults(
  defineProps<{
    open: boolean
    grant: Grant | null
    auditEntries: readonly AuditEntry[]
    busy?: boolean
  }>(),
  { busy: false },
)

const emit = defineEmits<{
  close: []
  navigate: [path: string]
  revoke: [grant: Grant]
}>()

const revokeOpen = ref(false)

const stateView = computed(() =>
  props.grant === null ? null : grantStateView(props.grant),
)
const stateTimestamp = computed(() =>
  props.grant === null ? null : grantStateTimestamp(props.grant),
)
const events = computed<AuditEntry[]>(() =>
  props.grant === null ? [] : grantAuditTrail(props.auditEntries, props.grant).slice(-5).reverse(),
)

const explanation = computed<string>(() => {
  const view = stateView.value
  if (view === null || view.explanationKey === null) return ''
  if (view.explanationKey === 'permissions.state.revoked.explanation') {
    return translate('permissions.state.revoked.explanation', {
      timestamp: stateTimestamp.value ?? '',
    })
  }
  return translate(view.explanationKey as Parameters<typeof translate>[0])
})

const details = computed<KeyValueItem[]>(() => {
  const grant = props.grant
  if (grant === null) return []
  const items: KeyValueItem[] = [
    {
      label: translate('permissions.detail.consumer'),
      value: grant.consumer,
      mono: true,
    },
    {
      label: translate('permissions.detail.provider'),
      value: grant.provider,
      mono: true,
    },
    {
      label: translate('permissions.detail.capability'),
      value: grant.capability,
      mono: true,
    },
    {
      label: translate('permissions.detail.interface'),
      value: grant.capability.split(':')[0] ?? '',
      mono: true,
    },
    {
      label: translate('permissions.detail.scope'),
      value:
        Object.keys(grant.scope).length === 0
          ? translate('permissions.scope.none')
          : JSON.stringify(grant.scope),
      mono: Object.keys(grant.scope).length > 0,
    },
    {
      label: translate('permissions.detail.grantedBy'),
      value: `${formatRelativeTime(grant.granted_at)} · ${grant.granted_by} (${grant.granted_at})`,
      mono: true,
    },
  ]
  if (grant.reason !== '') {
    items.push({ label: translate('permissions.detail.reason'), value: grant.reason })
  }
  return items
})

function consumerLink(grant: Grant): string | null {
  return grant.consumer.startsWith('plugin:')
    ? `/plugins/${encodeURIComponent(grant.consumer.slice('plugin:'.length))}`
    : null
}

function providerLink(grant: Grant): string | null {
  return `/plugins/${encodeURIComponent(grant.provider)}`
}

function goAudit(): void {
  emit('navigate', '/permissions?tab=audit')
}
</script>

<template>
  <DsSidePanel
    :open="props.open && props.grant !== null"
    :title="`${translate('permissions.detail.title')} ${props.grant?.grant_id ?? ''}`"
    @close="emit('close')"
  >
    <div v-if="props.grant !== null" class="grant-detail">
      <div class="grant-detail__state">
        <DsStatusIndicator
          v-if="stateView !== null"
          :state="stateView.uiState"
          :object="props.grant?.consumer ?? ''"
          :label="translate(stateView.labelKey as Parameters<typeof translate>[0])"
        />
        <p v-if="explanation !== ''" class="grant-detail__explanation">{{ explanation }}</p>
      </div>

      <DsKeyValueList :items="details" />

      <div class="grant-detail__links">
        <DsRefDisplay
          v-if="consumerLink(props.grant) !== null"
          :value="props.grant.consumer"
          :link="consumerLink(props.grant)"
          @navigate="emit('navigate', $event)"
        />
        <DsRefDisplay v-else :value="props.grant.consumer" />
        <DsRefDisplay
          :value="props.grant.provider"
          :link="providerLink(props.grant)"
          @navigate="emit('navigate', $event)"
        />
        <DsRefDisplay
          :value="props.grant.capability"
          link="/capabilities"
          @navigate="emit('navigate', $event)"
        />
      </div>

      <section class="grant-detail__events" aria-labelledby="grant-events-label">
        <h3 id="grant-events-label" class="grant-detail__subtitle">
          {{ translate('permissions.detail.events') }}
        </h3>
        <DsEmptyState
          v-if="events.length === 0"
          :title="translate('permissions.detail.events.none')"
        />
        <ul v-else class="grant-detail__event-list">
          <li v-for="entry in events" :key="entry.entry_id" class="grant-detail__event">
            <span class="grant-detail__event-time">{{ formatRelativeTime(entry.ts) }}</span>
            <span class="grant-detail__event-action">{{ entry.action }}</span>
            <span class="grant-detail__event-result">{{ entry.result }}</span>
          </li>
        </ul>
        <DsButton variant="tertiary" @click="goAudit">
          {{ translate('permissions.detail.seeAudit') }}
        </DsButton>
      </section>

      <!-- UX-009: the danger action sits at the end of the zone. -->
      <div class="grant-detail__actions">
        <DsButton
          v-if="props.grant.state !== 'revoked'"
          variant="danger"
          @click="revokeOpen = true"
        >
          {{ translate('permissions.detail.revoke') }}
        </DsButton>
      </div>
    </div>

    <!-- CUI-802: confirmation naming consumer + capability, with the
         explicit immediate-effect mention (PERM-005). -->
    <DsConfirmationDialog
      :open="revokeOpen"
      :title="translate('permissions.revoke.title')"
      :description="
        translate('permissions.revoke.description', {
          consumer: props.grant?.consumer ?? '',
          capability: props.grant?.capability ?? '',
        })
      "
      :confirm-label="translate('permissions.revoke.confirm')"
      @confirm="
        () => {
          revokeOpen = false
          if (props.grant !== null) emit('revoke', props.grant)
        }
      "
      @cancel="revokeOpen = false"
    />
  </DsSidePanel>
</template>

<style scoped>
.grant-detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  padding: var(--orbit-space-4);
}

.grant-detail__state {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.grant-detail__explanation {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  line-height: var(--orbit-type-body-sm-line-height);
  color: var(--orbit-color-text-muted);
}

.grant-detail__links {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  align-items: flex-start;
}

.grant-detail__subtitle {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.grant-detail__events {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.grant-detail__event-list {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}

.grant-detail__event {
  display: flex;
  gap: var(--orbit-space-2);
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.grant-detail__event-time {
  color: var(--orbit-color-text-muted);
}

.grant-detail__event-action {
  font-family: var(--orbit-type-mono-family);
}

.grant-detail__actions {
  display: flex;
  justify-content: flex-end;
  padding-top: var(--orbit-space-3);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}
</style>
