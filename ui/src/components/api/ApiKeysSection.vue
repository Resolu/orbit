<script setup lang="ts">
/**
 * Principals `http-client:*` and named-key management (ui 09 §6, CUI-905,
 * OQ-05(b)/DEC-V23).
 *
 * The keys are the **only** writable surface of the page: creation and
 * revocation are confirmed and audited Core-side (07-02), the secret is
 * shown exactly once at creation and never again (SEC-004). The default
 * refusal (API-AUTH-001) is recalled at the top.
 */
import { computed, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import { translate } from '@/i18n'
import type { ApiKey, ApiKeyCreated } from '@/types/api-gateway'
import type { Grant } from '@/types/core-api'
import { formatRelativeTime } from '@/utils/time'

const props = defineProps<{
  keys: readonly ApiKey[]
  principals: readonly string[]
  grants: readonly Grant[]
  created: ApiKeyCreated | null
  busy: boolean
  error: string | null
}>()

const emit = defineEmits<{
  create: [name: string]
  revoke: [keyId: string, name: string]
  dismissCreated: []
  navigate: [path: string]
}>()

const newName = ref('')
const revokeTarget = ref<ApiKey | null>(null)

const activeKeys = computed(() => props.keys.filter((key) => key.state === 'active'))

function grantsOf(principal: string): Grant[] {
  return props.grants.filter((grant) => grant.consumer === principal)
}

function submitCreate(): void {
  const name = newName.value.trim()
  if (name === '') return
  emit('create', name)
}

function confirmRevoke(): void {
  const target = revokeTarget.value
  if (target === null) return
  emit('revoke', target.key_id, target.name)
  revokeTarget.value = null
}
</script>

<template>
  <section class="api-keys" data-testid="api-keys">
    <DsAlert level="info" :title="translate('api.keys.defaultRefusal')" />

    <header class="api-keys__header">
      <h2 class="api-keys__title">{{ translate('api.keys.title') }}</h2>
      <DsBadge
        :label="translate('api.keys.activeCount', { count: activeKeys.length })"
        variant="mono"
      />
    </header>

    <p v-if="props.error !== null" class="api-keys__error">{{ props.error }}</p>

    <div class="api-keys__create">
      <DsTextInput
        v-model="newName"
        :label="translate('api.keys.name')"
        :placeholder="translate('api.keys.namePlaceholder')"
      />
      <DsButton
        variant="primary"
        :disabled="props.busy || newName.trim() === ''"
        @click="submitCreate"
      >
        {{ translate('api.keys.create') }}
      </DsButton>
    </div>

    <!-- The secret is revealed exactly once, then dismissed for good. -->
    <div v-if="props.created !== null" class="api-keys__secret" data-testid="api-key-secret">
      <DsAlert level="success" :title="translate('api.keys.createdTitle', { name: props.created.name })">
        <p class="api-keys__secret-hint">{{ translate('api.keys.createdHint') }}</p>
        <DsCodeBlock :code="props.created.secret" language="text" />
        <DsButton variant="secondary" size="sm" @click="emit('dismissCreated')">
          {{ translate('api.keys.dismissSecret') }}
        </DsButton>
      </DsAlert>
    </div>

    <DsEmptyState
      v-if="props.keys.length === 0"
      :title="translate('api.keys.empty.title')"
      :description="translate('api.keys.empty.description')"
      icon="permissions"
    />

    <ul v-else class="api-keys__list">
      <li v-for="key in props.keys" :key="key.key_id" class="api-keys__item" :data-key="key.key_id">
        <div class="api-keys__item-head">
          <span class="api-keys__name">{{ key.name }}</span>
          <DsBadge :label="key.state" variant="mono" />
          <DsButton
            v-if="key.state === 'active'"
            variant="secondary"
            size="sm"
            @click="revokeTarget = key"
          >
            {{ translate('api.keys.revoke') }}
          </DsButton>
        </div>
        <dl class="api-keys__meta">
          <dt>{{ translate('api.keys.principal') }}</dt>
          <dd><DsRefDisplay :value="key.principal" /></dd>
          <dt>{{ translate('api.keys.createdAt') }}</dt>
          <dd>{{ key.created_at }} <span class="api-keys__muted">({{ key.created_by }})</span></dd>
          <dt>{{ translate('api.keys.lastUsed') }}</dt>
          <dd>
            {{ key.last_used_at ? formatRelativeTime(key.last_used_at) : translate('api.keys.never') }}
          </dd>
          <dt v-if="key.revoked_at">{{ translate('api.keys.revokedAt') }}</dt>
          <dd v-if="key.revoked_at">{{ key.revoked_at }} <span class="api-keys__muted">({{ key.revoked_by }})</span></dd>
        </dl>
        <div class="api-keys__grants">
          <span class="api-keys__muted">{{ translate('api.keys.grants') }}</span>
          <DsEmptyState
            v-if="grantsOf(key.principal).length === 0"
            :title="translate('api.keys.noGrants')"
            icon="permissions"
          />
          <ul v-else class="api-keys__grant-list">
            <li v-for="grant in grantsOf(key.principal)" :key="grant.grant_id">
              <DsRefDisplay :value="grant.capability" />
              <DsBadge :label="grant.state" variant="mono" />
            </li>
          </ul>
        </div>
      </li>
    </ul>

    <section v-if="props.principals.length > 0" class="api-keys__principals">
      <h3 class="api-keys__title">{{ translate('api.keys.principals') }}</h3>
      <ul class="api-keys__grant-list">
        <li v-for="principal in props.principals" :key="principal">
          <DsRefDisplay :value="principal" />
          <span class="api-keys__muted">
            {{ translate('api.keys.grantCount', { count: grantsOf(principal).length }) }}
          </span>
          <DsButton variant="ghost" size="sm" @click="emit('navigate', '/permissions?tab=grants')">
            {{ translate('api.detail.openPermissions') }}
          </DsButton>
        </li>
      </ul>
    </section>

    <DsConfirmationDialog
      :open="revokeTarget !== null"
      :title="translate('api.keys.revokeTitle')"
      :description="
        translate('api.keys.revokeDescription', {
          name: revokeTarget?.name ?? '',
          principal: revokeTarget?.principal ?? '',
        })
      "
      :confirm-label="translate('api.keys.revokeConfirm')"
      danger
      @cancel="revokeTarget = null"
      @confirm="confirmRevoke"
    />
  </section>
</template>

<style scoped>
.api-keys {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.api-keys__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.api-keys__title {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  text-transform: uppercase;
  color: var(--orbit-color-text-muted);
}

.api-keys__create {
  display: flex;
  gap: var(--orbit-space-2);
  align-items: flex-end;
  flex-wrap: wrap;
}

.api-keys__error {
  margin: 0;
  color: var(--orbit-color-feedback-error-text);
}

.api-keys__secret-hint {
  margin: 0 0 var(--orbit-space-2);
}

.api-keys__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
}

.api-keys__item {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-lg);
}

.api-keys__item-head {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.api-keys__name {
  font-weight: var(--orbit-type-label-weight);
}

.api-keys__meta {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: var(--orbit-space-1) var(--orbit-space-3);
  margin: 0;
}

.api-keys__meta dt {
  color: var(--orbit-color-text-muted);
}

.api-keys__meta dd {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--orbit-space-1);
  flex-wrap: wrap;
  min-width: 0;
}

.api-keys__grants {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.api-keys__grant-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.api-keys__grant-list li {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.api-keys__muted {
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.api-keys__principals {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}
</style>
