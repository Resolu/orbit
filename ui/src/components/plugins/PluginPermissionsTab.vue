<script setup lang="ts">
/**
 * Permissions tab of the plugin detail page (prompt 05-04 task 6,
 * ui 05 §3.1): the grants of the plugin as **consumer** (capability, state,
 * granted at / by), the plugin's pending requests at the top, revocation
 * behind a simple confirmation naming consumer + capability (CUI-802), and
 * the cross-links to `/permissions` and the audit history (CUI-106).
 *
 * The tab reuses the page controller (`usePermissions` restricted to one
 * consumer) so the datasets stay consistent with the `/permissions` page.
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { grantStateView } from '@/services/permissions'
import { translate } from '@/i18n'
import { usePermissions } from '@/composables/usePermissions'
import { useRouterStore } from '@/stores/router'
import { formatRelativeTime } from '@/utils/time'
import type { AccessRequest, Grant } from '@/types/core-api'

const props = defineProps<{
  pluginId: string
}>()

const router = useRouterStore()

const controller = usePermissions({ consumer: `plugin:${props.pluginId}` })
const { loading, loadFailed, grants, requests, pendingCount } = controller

const revokeOpen = ref(false)
const revokeBusy = ref(false)
const revokeTarget = ref<Grant | null>(null)

const GRANT_COLUMNS: TableColumn[] = [
  { key: 'capability', label: translate('permissions.column.capability'), priority: 'primary', mono: true },
  { key: 'state', label: translate('permissions.column.state'), priority: 'primary' },
  { key: 'granted_at', label: translate('permissions.column.grantedAt'), priority: 'secondary' },
  { key: 'granted_by', label: translate('permissions.column.grantedBy'), priority: 'secondary' },
]

const REQUEST_COLUMNS: TableColumn[] = [
  { key: 'capability', label: translate('permissions.column.capability'), priority: 'primary', mono: true },
  { key: 'state', label: translate('permissions.column.state'), priority: 'primary' },
  { key: 'reason', label: translate('permissions.requests.reason'), priority: 'secondary' },
]

const pluginRequests = computed<AccessRequest[]>(() =>
  requests.value.filter((request) => request.consumer === `plugin:${props.pluginId}`),
)
const pendingRequests = computed<AccessRequest[]>(() =>
  pluginRequests.value.filter((request) => request.state === 'pending'),
)
const decidedRequests = computed<AccessRequest[]>(() =>
  pluginRequests.value.filter((request) => request.state !== 'pending'),
)


function openRevoke(grant: Grant): void {
  revokeTarget.value = grant
  revokeOpen.value = true
}

async function onRevokeConfirmed(): Promise<void> {
  const grant = revokeTarget.value
  if (grant === null) return
  revokeBusy.value = true
  try {
    await controller.revokeGrant(grant)
    revokeOpen.value = false
  } finally {
    revokeBusy.value = false
  }
}

function goPermissions(): void {
  router.navigate('/permissions')
}

function goPermissionsAudit(): void {
  router.navigate('/permissions?tab=audit')
}

onMounted(() => {
  controller.start()
})
onUnmounted(() => controller.stop())
</script>

<template>
  <div class="plugin-permissions" data-testid="plugin-permissions-tab">
    <p class="plugin-permissions__summary">
      {{ translate('plugins.detail.permissions.summary', { count: grants.length }) }}
      <span v-if="pendingCount > 0" class="plugin-permissions__pending">
        {{ translate('plugins.detail.permissions.pending', { count: pendingCount }) }}
      </span>
    </p>

    <DsSkeleton v-if="loading" variant="rect" height="var(--orbit-space-12)" />

    <DsEmptyState
      v-else-if="loadFailed"
      :title="translate('permissions.error.generic')"
      :description="translate('ds.error.description')"
      icon="error"
      :action-label="translate('ds.common.retry')"
      primary-action
      @action="controller.load()"
    />

    <template v-else>
      <!-- Pending requests first (ui 05 §3.1). -->
      <section v-if="pendingRequests.length > 0" class="plugin-permissions__section">
        <h3 class="plugin-permissions__title">
          {{ translate('plugins.detail.permissions.requestsTitle') }}
        </h3>
        <DsTable
          :label="translate('plugins.detail.permissions.requestsTitle')"
          :columns="REQUEST_COLUMNS"
          :rows="pendingRequests as unknown as Record<string, unknown>[]"
          row-key="request_id"
        >
          <template #cell-capability="{ row }">
            <DsRefDisplay :value="String(row['capability'])" />
          </template>
          <template #cell-state>
            <DsBadge
              :label="translate('permissions.requests.state.pending')"
              variant="status"
              state="pending"
            />
          </template>
          <template #cell-reason="{ row: requestRow }">
            <span class="plugin-permissions__hint">{{ String(requestRow['reason'] ?? '') }}</span>
          </template>
        </DsTable>
        <DsButton variant="secondary" @click="goPermissions">
          {{ translate('plugins.detail.permissions.decideLink') }}
        </DsButton>
      </section>

      <DsEmptyState
        v-if="grants.length === 0 && pendingRequests.length === 0"
        :title="translate('permissions.empty.title')"
        :description="translate('permissions.empty.description')"
        icon="permissions"
        :action-label="translate('plugins.detail.permissions.openPage')"
        primary-action
        @action="goPermissions"
      />

      <section v-else class="plugin-permissions__section">
        <h3 class="plugin-permissions__title">
          {{ translate('plugins.detail.permissions.grantsTitle') }}
        </h3>
        <DsTable
          :label="translate('plugins.detail.permissions.grantsTitle')"
          :columns="GRANT_COLUMNS"
          :rows="grants as unknown as Record<string, unknown>[]"
          row-key="grant_id"
        >
          <template #cell-capability="{ row }">
            <DsRefDisplay :value="(row as unknown as Grant).capability" />
          </template>
          <template #cell-state="{ row }">
            <span class="plugin-permissions__state">
              <DsStatusIndicator
                :state="grantStateView((row as unknown as Grant)).uiState"
                :object="(row as unknown as Grant).consumer"
                :label="translate(grantStateView((row as unknown as Grant)).labelKey as Parameters<typeof translate>[0])"
              />
            </span>
          </template>
          <template #cell-granted_at="{ row }">
            <span class="plugin-permissions__hint">{{ formatRelativeTime((row as unknown as Grant).granted_at) }}</span>
          </template>
          <template #cell-granted_by="{ row }">
            <span class="plugin-permissions__hint">{{ (row as unknown as Grant).granted_by }}</span>
          </template>
        </DsTable>

        <!-- Revocation: simple confirmation naming consumer + capability. -->
        <div class="plugin-permissions__row-actions">
          <DsButton
            v-for="grant in grants.filter((candidate) => candidate.state === 'active')"
            :key="`revoke-${grant.grant_id}`"
            variant="danger"
            @click="openRevoke(grant)"
          >
            {{ translate('permissions.detail.revoke') }} ·
            {{ grant.capability }}
          </DsButton>
        </div>
      </section>

      <section v-if="decidedRequests.length > 0" class="plugin-permissions__section">
        <h3 class="plugin-permissions__title">
          {{ translate('plugins.detail.permissions.decidedTitle') }}
        </h3>
        <ul class="plugin-permissions__list">
          <li v-for="request in decidedRequests" :key="request.request_id">
            <DsRefDisplay :value="request.capability" />
            <DsBadge
              :label="translate(`permissions.requests.state.${request.state}` as Parameters<typeof translate>[0])"
              :variant="request.state === 'granted' ? 'status' : 'neutral'"
              :state="request.state === 'granted' ? 'completed' : 'cancelled'"
            />
          </li>
        </ul>
      </section>

      <!-- CUI-106: cross-links to the central page and the audit history. -->
      <div class="plugin-permissions__links">
        <DsButton variant="tertiary" @click="goPermissions">
          {{ translate('plugins.detail.permissions.openPage') }}
        </DsButton>
        <DsButton variant="tertiary" @click="goPermissionsAudit">
          {{ translate('plugins.detail.permissions.auditLink') }}
        </DsButton>
      </div>
    </template>

    <DsConfirmationDialog
      :open="revokeOpen"
      :title="translate('permissions.revoke.title')"
      :description="translate('permissions.revoke.description', {
        consumer: revokeTarget?.consumer ?? '',
        capability: revokeTarget?.capability ?? '',
      })"
      :confirm-label="translate('permissions.revoke.confirm')"
      :cancel-label="translate('ds.common.cancel')"
      danger
      @confirm="onRevokeConfirmed"
      @cancel="revokeOpen = false"
    />
  </div>
</template>

<style scoped>
.plugin-permissions {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.plugin-permissions__summary {
  margin: 0;
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-muted);
}

.plugin-permissions__pending {
  margin-left: var(--orbit-space-2);
  font-weight: var(--orbit-font-weight-medium);
  color: var(--orbit-color-text-primary);
}

.plugin-permissions__section {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.plugin-permissions__title {
  margin: 0;
  font-size: var(--orbit-type-body-md-size);
  font-weight: var(--orbit-font-weight-medium);
  color: var(--orbit-color-text-primary);
}

.plugin-permissions__state,
.plugin-permissions__hint {
  font-size: var(--orbit-type-body-sm-size);
  color: var(--orbit-color-text-primary);
}

.plugin-permissions__row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
}

.plugin-permissions__list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.plugin-permissions__list li {
  display: flex;
  align-items: baseline;
  gap: var(--orbit-space-2);
}

.plugin-permissions__links {
  display: flex;
  gap: var(--orbit-space-2);
}
</style>
