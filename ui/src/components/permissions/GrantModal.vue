<script setup lang="ts">
/**
 * Grant modal — level-4 dialog, one screen (prompt 05-04 task 3, ui 08 §4,
 * CUI-803): consumer (known principals + free input), capability (active
 * inventory, CAP-001), optional scope, the **Consequences** section in
 * domain language, and the DEC-V11 notice (a capability never declared by
 * the consumer can still be granted). Serves both the spontaneous « + Grant
 * » flow and a pending-request decision (CUI-804).
 *
 * `kind: tool` capabilities flagged `risk: dangerous` require the
 * reinforced confirmation (CUI-604/CONFIRM-002: type the capability
 * reference; explicit audited-invocations reminder).
 */
import { computed, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCheckbox from '@/components/ds/forms/DsCheckbox.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import type { AdminCapability, AccessRequest } from '@/types/core-api'

const props = withDefaults(
  defineProps<{
    open: boolean
    capabilities: readonly AdminCapability[]
    knownConsumers: readonly string[]
    /** `create` (spontaneous), `grant`/`reject` (request decision, CUI-804). */
    mode?: 'create' | 'grant' | 'reject'
    /** A pending request pre-fills consumer + capability (CUI-804). */
    request?: AccessRequest | null
    /** Busy flag while the Core applies the decision. */
    busy?: boolean
  }>(),
  { mode: 'create', request: null, busy: false },
)

const emit = defineEmits<{
  cancel: []
  submit: [
    input: {
      mode: 'create' | 'grant' | 'reject'
      consumer: string
      capability: string
      reason: string
      scope: string
      notify: boolean
      /**
       * CUI-604/CONFIRM-002 (06-03): true only when the reinforced
       * confirmation was required **and** satisfied (`canSubmit` guarantees
       * the typed reference matched). The Core still checks it server-side.
       */
      dangerousConfirmed: boolean
    },
  ]
}>()

const consumerMode = ref<'known' | 'free'>('known')
const consumerKnown = ref<string>('')
const consumerFree = ref<string>('')
const capabilityRef = ref<string>('')
const scope = ref('')
const reason = ref('')
const notify = ref(true)
const dangerousConfirmed = ref('')

const consumerOptions = computed<SelectOption[]>(() =>
  props.knownConsumers.map((principal) => ({ value: principal, label: principal })),
)

const capabilityOptions = computed<SelectOption[]>(() =>
  props.capabilities.map((capability) => ({
    value: capability.ref,
    label: capability.ref,
    description: capability.description,
  })),
)

const selectedCapability = computed<AdminCapability | null>(
  () => props.capabilities.find((capability) => capability.ref === capabilityRef.value) ?? null,
)

const isDangerousTool = computed(
  () => selectedCapability.value?.kind === 'tool' && selectedCapability.value?.risk === 'dangerous',
)

const consumer = computed<string>(() =>
  consumerMode.value === 'known' ? consumerKnown.value : consumerFree.value.trim(),
)

const isDecision = computed(() => props.mode !== 'create')

/** CUI-604/CONFIRM-002 reinforcement applies when granting a dangerous tool,
 * whether spontaneously or from a request. */
const requiresDangerousConfirmation = computed(() => isDangerousTool.value && props.mode !== 'reject')

const canSubmit = computed(
  () =>
    !props.busy &&
    consumer.value !== '' &&
    capabilityRef.value !== '' &&
    (!requiresDangerousConfirmation.value || dangerousConfirmed.value === capabilityRef.value),
)

const submitLabel = computed(() =>
  props.mode === 'grant'
    ? translate('permissions.requests.decide.grant')
    : props.mode === 'reject'
      ? translate('permissions.requests.decide.reject')
      : translate('permissions.grant.submit'),
)

const modalTitle = computed(() =>
  isDecision.value ? translate('permissions.requests.decide.title') : translate('permissions.grant.title'),
)

const submitVariant = computed(() => (props.mode === 'reject' ? 'danger' : 'primary'))

const consequences = computed<string>(() =>
  translate('permissions.grant.consequences', {
    consumer: consumer.value || '—',
    capability: capabilityRef.value || '—',
  }),
)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    consumerMode.value = 'known'
    consumerKnown.value = props.request?.consumer ?? (props.knownConsumers[0] ?? '')
    consumerFree.value = ''
    capabilityRef.value = props.request?.capability ?? ''
    scope.value = ''
    reason.value = props.request?.reason ?? ''
    notify.value = true
    dangerousConfirmed.value = ''
  },
)

function switchConsumerMode(mode: 'known' | 'free'): void {
  consumerMode.value = mode
}

function submit(): void {
  if (!canSubmit.value || props.busy) return
  emit('submit', {
    mode: props.mode,
    consumer: consumer.value,
    capability: capabilityRef.value,
    reason: reason.value.trim(),
    scope: scope.value.trim(),
    notify: notify.value,
    // Only true when the reinforced dialogue was completed (CUI-604).
    dangerousConfirmed: requiresDangerousConfirmation.value,
  })
}
</script>

<template>
  <div
    v-if="props.open"
    class="grant-modal__backdrop"
    role="presentation"
    @click.self="emit('cancel')"
  >
    <section
      class="grant-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="modalTitle"
    >
      <header class="grant-modal__header">
        <h2 class="grant-modal__title">{{ modalTitle }}</h2>
        <DsButton variant="ghost" :aria-label="translate('ds.common.cancel')" @click="emit('cancel')">
          ✕
        </DsButton>
      </header>

      <div class="grant-modal__body">
        <!-- Decision mode (CUI-804): consumer and capability come from the
             request and are not editable. -->
        <template v-if="isDecision">
          <div class="grant-modal__field">
            <span class="grant-modal__label">{{ translate('permissions.grant.consumer') }}</span>
            <DsRefDisplay :value="consumer" :copyable="false" />
          </div>
          <div class="grant-modal__field">
            <span class="grant-modal__label">{{ translate('permissions.grant.capability') }}</span>
            <DsRefDisplay :value="capabilityRef" :copyable="false" />
          </div>
        </template>
        <template v-else>
          <div class="grant-modal__field">
            <div class="grant-modal__segmented" role="tablist" :aria-label="translate('permissions.grant.consumer')">
              <button
                type="button"
                role="tab"
                class="grant-modal__mode"
                :aria-selected="consumerMode === 'known'"
                :class="{ 'grant-modal__mode--active': consumerMode === 'known' }"
                @click="switchConsumerMode('known')"
              >
                {{ translate('permissions.grant.consumer.known') }}
              </button>
              <button
                type="button"
                role="tab"
                class="grant-modal__mode"
                :aria-selected="consumerMode === 'free'"
                :class="{ 'grant-modal__mode--active': consumerMode === 'free' }"
                @click="switchConsumerMode('free')"
              >
                {{ translate('permissions.grant.consumer.freeInput') }}
              </button>
            </div>
            <DsSelect
              v-if="consumerMode === 'known'"
              v-model="consumerKnown"
              :label="translate('permissions.grant.consumer')"
              :options="consumerOptions"
              :hint="translate('permissions.grant.consumer.hint')"
            />
            <DsTextInput
              v-else
              v-model="consumerFree"
              :label="translate('permissions.grant.consumer')"
              :hint="translate('permissions.grant.consumer.hint')"
              placeholder="plugin:ci-monitor"
            />
          </div>

          <DsSelect
            v-model="capabilityRef"
            :label="translate('permissions.grant.capability')"
            :options="capabilityOptions"
            :hint="translate('permissions.grant.capability.hint')"
          />
        </template>

        <DsAlert
          v-if="props.mode === 'create' && capabilityRef !== ''"
          level="info"
          :title="translate('permissions.grant.notDeclared')"
        />

        <div class="grant-modal__row">
          <DsTextInput
            v-model="scope"
            :label="translate('permissions.grant.scope')"
            :placeholder="translate('permissions.grant.scope.placeholder')"
          />
          <DsTextInput
            v-model="reason"
            :label="translate('permissions.grant.reason')"
            :placeholder="translate('permissions.grant.reason.placeholder')"
          />
        </div>

        <section class="grant-modal__consequences" aria-labelledby="grant-consequences-label">
          <h3 id="grant-consequences-label" class="grant-modal__subtitle">
            {{ translate('permissions.grant.consequences.title') }}
          </h3>
          <p class="grant-modal__consequences-text">{{ consequences }}</p>
          <DsAlert
            v-if="requiresDangerousConfirmation"
            level="error"
            :title="translate('permissions.grant.dangerous')"
          />
          <DsTextInput
            v-if="requiresDangerousConfirmation"
            v-model="dangerousConfirmed"
            :label="translate('permissions.grant.dangerousConfirm')"
            :placeholder="capabilityRef"
          />
        </section>

        <DsCheckbox v-model="notify" :label="translate('permissions.grant.notify')" />
      </div>

      <footer class="grant-modal__footer">
        <DsButton variant="secondary" :disabled="props.busy" @click="emit('cancel')">
          {{ translate('ds.common.cancel') }}
        </DsButton>
        <DsButton :variant="submitVariant" :disabled="!canSubmit" @click="submit">
          {{ submitLabel }}
        </DsButton>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.grant-modal__backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--orbit-layout-z-modal);
  display: grid;
  place-items: center;
  background-color: color-mix(in srgb, var(--orbit-color-background-primary) 60%, transparent);
}

.grant-modal {
  display: flex;
  flex-direction: column;
  width: min(640px, calc(100vw - var(--orbit-space-8)));
  max-height: calc(100vh - var(--orbit-space-8));
  overflow: hidden;
  background: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-lg);
  box-shadow: var(--orbit-shadow-overlay);
}

.grant-modal__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--orbit-space-3) var(--orbit-space-4);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.grant-modal__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
  font-weight: var(--orbit-type-title-weight);
  line-height: var(--orbit-type-title-md-line-height);
  color: var(--orbit-color-text-primary);
}

.grant-modal__body {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-4);
  overflow-y: auto;
}

.grant-modal__field {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.grant-modal__label {
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-primary);
}

.grant-modal__segmented {
  display: inline-flex;
  gap: var(--orbit-space-half);
}

.grant-modal__mode {
  padding: var(--orbit-space-half) var(--orbit-space-2);
  font-size: var(--orbit-type-label-size);
  color: var(--orbit-color-text-muted);
  background: transparent;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.grant-modal__mode--active {
  color: var(--orbit-color-text-primary);
  background: var(--orbit-color-surface-secondary);
}

.grant-modal__row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--orbit-space-3);
}

.grant-modal__consequences {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3);
  background: var(--orbit-color-surface-secondary);
  border-radius: var(--orbit-radius-md);
}

.grant-modal__subtitle {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.grant-modal__consequences-text {
  margin: 0;
  font-size: var(--orbit-type-body-md-size);
  line-height: var(--orbit-type-body-md-line-height);
  color: var(--orbit-color-text-primary);
}

.grant-modal__footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3) var(--orbit-space-4);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}
</style>
