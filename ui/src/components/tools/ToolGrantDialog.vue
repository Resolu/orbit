<script setup lang="ts">
/**
 * Tool grant dialog (prompt 06-03, ui 06 §3) — the CUI-803 semantic
 * specialised to one (consumer, tool) pair: consequences in domain
 * language, revocable, audited. A `dangerous` tool requires the
 * reinforced confirmation (CUI-604/CONFIRM-002): the exact reference
 * typed by the human + the explicit « invocations are always audited »
 * reminder — and the flag it emits is **checked server-side**
 * (`dangerous_confirmed`, CUI-1701): the dialogue is never the protection.
 */
import { computed, nextTick, ref, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'

const props = withDefaults(
  defineProps<{
    open: boolean
    /** The tool being granted (its ref carries the @major identity). */
    toolRef: string
    toolName: string
    risk: 'safe' | 'effectful' | 'dangerous' | null
    /** Fixed consumer (row action); `null` opens the consumer picker. */
    consumer?: string | null
    knownConsumers?: readonly string[]
    busy?: boolean
  }>(),
  { consumer: null, knownConsumers: () => [], busy: false },
)

const emit = defineEmits<{
  cancel: []
  confirm: [input: { consumer: string; dangerousConfirmed: boolean }]
}>()

const cancelButton = ref<InstanceType<typeof DsButton> | null>(null)
const dialog = ref<HTMLElement | null>(null)
const typed = ref('')
const pickedConsumer = ref('')

const isDangerous = computed(() => props.risk === 'dangerous')

const consumerOptions = computed<SelectOption[]>(() =>
  props.knownConsumers.map((principal) => ({ value: principal, label: principal })),
)

const effectiveConsumer = computed(() =>
  props.consumer !== null && props.consumer !== undefined
    ? props.consumer
    : pickedConsumer.value,
)

const canConfirm = computed(
  () =>
    !props.busy &&
    effectiveConsumer.value.trim() !== '' &&
    (!isDangerous.value || typed.value === props.toolRef),
)

const consequences = computed(() =>
  translate('tools.grant.consequences', {
    consumer: effectiveConsumer.value || '—',
    tool: props.toolName,
  }),
)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    typed.value = ''
    pickedConsumer.value = props.knownConsumers[0] ?? ''
    // CONFIRM-004: focus starts on Cancel, never on the destructive action.
    void nextTick(() => cancelButton.value?.$el?.focus())
  },
)

function cancel(): void {
  emit('cancel')
}

/** CONFIRM-003: focus trap inside the modal. */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    cancel()
    return
  }
  if (event.key !== 'Tab') return
  const focusables = dialog.value?.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not(:disabled), [href], [tabindex]:not([tabindex="-1"])',
  )
  if (!focusables || focusables.length === 0) {
    event.preventDefault()
    return
  }
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const active = document.activeElement
  if (!event.shiftKey && active === last) {
    event.preventDefault()
    first?.focus()
  } else if (event.shiftKey && active === first) {
    event.preventDefault()
    last?.focus()
  }
}

function confirm(): void {
  if (!canConfirm.value) return
  emit('confirm', {
    consumer: effectiveConsumer.value.trim(),
    // The traced decision marker (CUI-604): the Core refuses the grant
    // without it and journals the refusal — the flag alone is never a
    // protection either (CUI-1701).
    dangerousConfirmed: isDangerous.value,
  })
}

useEscapeLayer(
  computed(() => props.open),
  () => cancel(),
)
</script>

<template>
  <div
    v-if="props.open"
    class="tool-grant__backdrop"
    role="presentation"
    @click.self="cancel"
  >
    <section
      ref="dialog"
      class="tool-grant"
      role="dialog"
      aria-modal="true"
      :aria-label="translate('tools.grant.title')"
      @keydown="onKeydown"
    >
      <header class="tool-grant__header">
        <h2 class="tool-grant__title">{{ translate('tools.grant.title') }}</h2>
        <DsButton variant="ghost" :aria-label="translate('ds.common.cancel')" @click="cancel">
          ✕
        </DsButton>
      </header>

      <div class="tool-grant__body">
        <div class="tool-grant__field">
          <span class="tool-grant__label">{{ translate('tools.grant.tool') }}</span>
          <DsRefDisplay :value="props.toolRef" />
        </div>

        <div v-if="props.consumer !== null && props.consumer !== undefined" class="tool-grant__field">
          <span class="tool-grant__label">{{ translate('tools.grant.consumer') }}</span>
          <DsRefDisplay :value="props.consumer" />
        </div>
        <div v-else class="tool-grant__field">
          <DsSelect
            v-model="pickedConsumer"
            :label="translate('tools.grant.consumer')"
            :options="consumerOptions"
            :hint="translate('permissions.grant.consumer.hint')"
          />
        </div>

        <!-- CUI-803: consequences in domain language — who gains what,
             revocable, audited. -->
        <section class="tool-grant__consequences" aria-labelledby="tool-grant-consequences">
          <h3 id="tool-grant-consequences" class="tool-grant__subtitle">
            {{ translate('permissions.grant.consequences.title') }}
          </h3>
          <p class="tool-grant__consequences-text">{{ consequences }}</p>
          <DsAlert
            v-if="isDangerous"
            level="error"
            :title="translate('permissions.grant.dangerous')"
          />
          <DsTextInput
            v-if="isDangerous"
            v-model="typed"
            :label="translate('tools.grant.dangerousConfirm')"
            :placeholder="props.toolRef"
          />
        </section>
      </div>

      <footer class="tool-grant__footer">
        <DsButton ref="cancelButton" variant="secondary" :disabled="props.busy" @click="cancel">
          {{ translate('ds.common.cancel') }}
        </DsButton>
        <DsButton variant="primary" :disabled="!canConfirm" @click="confirm">
          {{ translate('tools.grant.confirm') }}
        </DsButton>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.tool-grant__backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--orbit-layout-z-modal);
  display: grid;
  place-items: center;
  background-color: color-mix(in srgb, var(--orbit-color-background-primary) 60%, transparent);
}

.tool-grant {
  display: flex;
  flex-direction: column;
  width: min(560px, calc(100vw - var(--orbit-space-8)));
  max-height: calc(100vh - var(--orbit-space-8));
  overflow: hidden;
  background: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-lg);
  box-shadow: var(--orbit-shadow-overlay);
}

.tool-grant__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--orbit-space-3) var(--orbit-space-4);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.tool-grant__title {
  margin: 0;
  font-size: var(--orbit-type-title-md-size);
  font-weight: var(--orbit-type-title-weight);
  line-height: var(--orbit-type-title-md-line-height);
  color: var(--orbit-color-text-primary);
}

.tool-grant__body {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-4);
  overflow-y: auto;
}

.tool-grant__field {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-1);
}

.tool-grant__label {
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-primary);
}

.tool-grant__consequences {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
}

.tool-grant__subtitle {
  margin: 0;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-muted);
  text-transform: uppercase;
}

.tool-grant__consequences-text {
  margin: 0;
  color: var(--orbit-color-text-primary);
}

.tool-grant__footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-3) var(--orbit-space-4);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}
</style>
