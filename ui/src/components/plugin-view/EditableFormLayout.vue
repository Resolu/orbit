<script setup lang="ts">
/**
 * Editable `Form Layout` of `orbit.view/2` (15-08 §2.6, 15-09 §5.3).
 *
 * The initial values come from the descriptor bindings; every edit changes a
 * local, bounded copy. On submit the named values are handed to the view
 * action through the render context (`context.runAction`), never written to
 * the configuration directly (the handler decides, 15-10). Required fields,
 * per-field `error_key`, confirmation and double submission are handled here.
 */
import { computed, nextTick, reactive, ref, useId, watch } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsFormLayout from '@/components/ds/forms/DsFormLayout.vue'
import DsCheckbox from '@/components/ds/forms/DsCheckbox.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import DsTextarea from '@/components/ds/forms/DsTextarea.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'
import type { SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import type { ViewFormField, ViewFormNode } from '@/types/view-descriptor'

import { useViewRenderContext } from './view-render-context'

const props = defineProps<{ node: ViewFormNode }>()
const context = useViewRenderContext()
const uid = useId()

const rootEl = ref<HTMLElement | null>(null)
const values = reactive<Record<string, unknown>>({})
const errors = reactive<Record<string, string>>({})
const formError = ref('')
const localSubmitting = ref(false)

const fields = computed(() => props.node.fields)
const submitAction = computed(() => props.node.submit?.action ?? null)
const running = computed(
  () => submitAction.value !== null && context.isActionRunning(submitAction.value),
)
const busy = computed(() => localSubmitting.value || running.value)
const twoColumn = computed(() => props.node.variant === 'two-column')
const formLabel = computed(() => {
  const key = props.node.a11y?.name_key
  if (key === undefined) return ''
  const resolved = context.resolveText({ key })
  return resolved.ok ? resolved.text : context.confinedErrorText
})

function fieldKey(field: ViewFormField, index: number): string {
  return field.key ?? `field-${String(index)}`
}

function controlId(field: ViewFormField, index: number): string {
  return `${uid}-${fieldKey(field, index)}`
}

function labelOf(field: ViewFormField): string {
  const resolved = context.resolveText(field.label)
  return resolved.ok ? resolved.text : context.confinedErrorText
}

function helpOf(field: ViewFormField): string {
  if (field.help === undefined) return ''
  const resolved = context.resolveText(field.help)
  return resolved.ok ? resolved.text : context.confinedErrorText
}

function declaredError(field: ViewFormField): string | null {
  if (field.error_key === undefined) return null
  const resolved = context.resolveText({ key: field.error_key })
  return resolved.ok ? resolved.text : context.confinedErrorText
}

function errorOf(field: ViewFormField, index: number): string {
  const local = errors[fieldKey(field, index)]
  if (local !== undefined && local.length > 0) return local
  return declaredError(field) ?? ''
}

function optionsOf(field: ViewFormField): SelectOption[] {
  return (field.options ?? []).map((option) => ({
    value: option.value,
    label: (() => {
      const resolved = context.resolveText(option.label)
      return resolved.ok ? resolved.text : context.confinedErrorText
    })(),
  }))
}

function initialValue(field: ViewFormField): unknown {
  const raw = context.resolveValue(field.value)
  switch (field.control) {
    case 'checkbox':
    case 'toggle':
      return raw === true
    case 'number':
      return typeof raw === 'number' && Number.isFinite(raw) ? raw : null
    case 'select':
      if (raw === null || raw === undefined) return null
      return typeof raw === 'string' ? raw : String(raw)
    default:
      if (raw === null || raw === undefined) return ''
      return typeof raw === 'string' ? raw : String(raw)
  }
}

function reset(): void {
  for (const key of Object.keys(values)) delete values[key]
  for (const key of Object.keys(errors)) delete errors[key]
  formError.value = ''
  for (const [index, field] of props.node.fields.entries()) {
    values[fieldKey(field, index)] = initialValue(field)
  }
}

watch(() => props.node.id, reset, { immediate: true })

function stringValue(key: string): string {
  const value = values[key]
  return value === null || value === undefined ? '' : String(value)
}

function selectValue(key: string): string | null {
  const value = values[key]
  return typeof value === 'string' ? value : null
}

function boolValue(key: string): boolean {
  return values[key] === true
}

function numberText(key: string): string {
  const value = values[key]
  return typeof value === 'number' && Number.isFinite(value) ? String(value) : ''
}

function setNumber(key: string, raw: string): void {
  const trimmed = raw.trim()
  if (trimmed.length === 0) {
    values[key] = null
    return
  }
  const parsed = Number(trimmed)
  // Keep the raw string when it is not a finite number: validation reports it.
  values[key] = Number.isFinite(parsed) ? parsed : trimmed
}

function validate(): boolean {
  let firstInvalid: string | null = null
  for (const [index, field] of fields.value.entries()) {
    const key = fieldKey(field, index)
    delete errors[key]
    const value = values[key]
    if (field.control === 'number' && value !== null && typeof value !== 'number') {
      errors[key] = translate('pluginView.form.invalidNumber')
      firstInvalid ??= key
      continue
    }
    if (field.required !== true) continue
    const valid =
      field.control === 'checkbox' || field.control === 'toggle'
        ? value === true
        : field.control === 'number'
          ? typeof value === 'number' && Number.isFinite(value)
          : typeof value === 'string'
            ? value.trim().length > 0
            : value !== null && value !== undefined
    if (!valid) {
      errors[key] = declaredError(field) ?? translate('pluginView.form.required')
      firstInvalid ??= key
    }
  }
  if (firstInvalid !== null) {
    formError.value = translate('pluginView.form.invalid')
    return false
  }
  formError.value = ''
  return true
}

async function focusFirstError(): Promise<void> {
  await nextTick()
  const root = rootEl.value
  if (root === null) return
  const target = root.querySelector<HTMLElement>(
    '[data-invalid="true"] input, [data-invalid="true"] textarea, [data-invalid="true"] button',
  )
  target?.focus()
}

async function onSubmit(): Promise<void> {
  if (busy.value) return
  const action = submitAction.value
  if (action === null) return
  if (!validate()) {
    await focusFirstError()
    return
  }
  const named: Record<string, unknown> = {}
  for (const [index, field] of fields.value.entries()) {
    if (field.key === undefined) continue
    named[field.key] = values[fieldKey(field, index)]
  }
  localSubmitting.value = true
  try {
    context.runAction(action, named, props.node.submit?.confirm)
  } finally {
    // The action's own in-flight state takes over for an invocation; this
    // guard only closes the synchronous double-click window.
    await nextTick()
    localSubmitting.value = false
  }
}
</script>

<template>
  <DsFormLayout :label="formLabel">
    <div
      ref="rootEl"
      class="pv-form-editable"
      :class="{ 'pv-form-editable--two-column': twoColumn }"
    >
      <div
        v-for="(field, index) in fields"
        :key="fieldKey(field, index)"
        class="pv-form-editable__field"
        :data-field-key="fieldKey(field, index)"
        :data-invalid="errorOf(field, index).length > 0 ? 'true' : 'false'"
      >
        <DsTextInput
          v-if="field.control === 'text'"
          :id="controlId(field, index)"
          :label="labelOf(field)"
          :model-value="stringValue(fieldKey(field, index))"
          :required="field.required === true"
          :error="errorOf(field, index)"
          :hint="helpOf(field)"
          :mono="field.mono === true"
          :disabled="busy"
          @update:modelValue="values[fieldKey(field, index)] = $event"
        />
        <DsTextInput
          v-else-if="field.control === 'number'"
          :id="controlId(field, index)"
          type="number"
          :label="labelOf(field)"
          :model-value="numberText(fieldKey(field, index))"
          :required="field.required === true"
          :error="errorOf(field, index)"
          :hint="helpOf(field)"
          :mono="field.mono === true"
          :disabled="busy"
          @update:modelValue="setNumber(fieldKey(field, index), $event)"
        />
        <DsTextarea
          v-else-if="field.control === 'textarea'"
          :id="controlId(field, index)"
          :label="labelOf(field)"
          :model-value="stringValue(fieldKey(field, index))"
          :rows="field.rows ?? 3"
          :required="field.required === true"
          :error="errorOf(field, index)"
          :hint="helpOf(field)"
          :disabled="busy"
          @update:modelValue="values[fieldKey(field, index)] = $event"
        />
        <DsSelect
          v-else-if="field.control === 'select'"
          :id="controlId(field, index)"
          :label="labelOf(field)"
          :model-value="selectValue(fieldKey(field, index))"
          :options="optionsOf(field)"
          :required="field.required === true"
          :error="errorOf(field, index)"
          :hint="helpOf(field)"
          :disabled="busy"
          @update:modelValue="values[fieldKey(field, index)] = $event"
        />
        <DsCheckbox
          v-else-if="field.control === 'checkbox'"
          :label="labelOf(field)"
          :model-value="boolValue(fieldKey(field, index))"
          :required="field.required === true"
          :error="errorOf(field, index)"
          :description="helpOf(field)"
          :disabled="busy"
          @update:modelValue="values[fieldKey(field, index)] = $event"
        />
        <DsToggle
          v-else
          :label="labelOf(field)"
          :model-value="boolValue(fieldKey(field, index))"
          :description="helpOf(field)"
          :error="errorOf(field, index)"
          :disabled="busy"
          @update:modelValue="values[fieldKey(field, index)] = $event"
        />
      </div>

      <div class="pv-form-editable__actions">
        <DsButton variant="primary" :disabled="busy" :loading="busy" @click="onSubmit">
          {{ translate('pluginView.form.submit') }}
        </DsButton>
      </div>
      <p v-if="formError.length > 0" class="pv-form-editable__error" role="alert" aria-live="assertive">
        {{ formError }}
      </p>
    </div>
  </DsFormLayout>
</template>

<style scoped>
.pv-form-editable {
  display: grid;
  gap: var(--orbit-space-4);
}

.pv-form-editable--two-column {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@media (max-width: 1279px) {
  .pv-form-editable--two-column {
    grid-template-columns: minmax(0, 1fr);
  }
}

.pv-form-editable__field {
  min-width: 0;
}

.pv-form-editable__actions {
  display: flex;
  justify-content: flex-end;
}

.pv-form-editable__error {
  margin: 0;
  color: var(--orbit-color-feedback-error-fg);
  font-size: var(--orbit-type-body-sm-size);
}
</style>
