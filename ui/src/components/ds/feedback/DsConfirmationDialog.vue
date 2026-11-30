<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'

import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'

import DsButton from '../buttons/DsButton.vue'
import DsTextInput from '../forms/DsTextInput.vue'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    description?: string
    confirmLabel: string
    cancelLabel?: string
    danger?: boolean
    /** CONFIRM-002: the destructive action stays disabled until the exact name is typed. */
    requireText?: string
  }>(),
  { description: '', cancelLabel: '', danger: true, requireText: '' },
)
const emit = defineEmits<{ confirm: []; cancel: [] }>()

const dialogId = useId()
const titleId = `${dialogId}-title`
const descriptionId = `${dialogId}-description`
const dialog = ref<HTMLElement | null>(null)
const cancelButton = ref<InstanceType<typeof DsButton> | null>(null)
const typed = ref('')

const cancelText = computed(() => props.cancelLabel || translate('ds.common.cancel'))
const requiresTyping = computed(() => props.requireText.length > 0)
const canConfirm = computed(() => !requiresTyping.value || typed.value === props.requireText)

watch(
  () => props.open,
  (open) => {
    if (!open) {
      typed.value = ''
      return
    }
    typed.value = ''
    // CONFIRM-004: focus starts on Cancel, never on the destructive action.
    void nextTick(() => cancelButton.value?.$el?.focus())
  },
  { immediate: true },
)

function cancel(): void {
  emit('cancel')
}

function confirm(): void {
  if (!canConfirm.value) return
  emit('confirm')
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

useEscapeLayer(
  computed(() => props.open),
  () => cancel(),
)
</script>

<template>
  <div v-if="props.open" class="ds-dialog-overlay">
    <div
      ref="dialog"
      class="ds-dialog"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      :aria-describedby="props.description ? descriptionId : undefined"
      @keydown="onKeydown"
    >
      <div class="ds-dialog__header">
        <h2 :id="titleId" class="ds-dialog__title">{{ props.title }}</h2>
        <p v-if="props.description" :id="descriptionId" class="ds-dialog__description">
          {{ props.description }}
        </p>
      </div>

      <DsTextInput
        v-if="requiresTyping"
        v-model="typed"
        :label="translate('ds.dialog.confirmText', { name: props.requireText })"
        mono
      />

      <div class="ds-dialog__actions">
        <DsButton ref="cancelButton" variant="secondary" @click="cancel">
          {{ cancelText }}
        </DsButton>
        <DsButton
          :variant="props.danger ? 'danger' : 'primary'"
          :disabled="!canConfirm"
          @click="confirm"
        >
          {{ props.confirmLabel }}
        </DsButton>
      </div>
    </div>
  </div>
</template>
