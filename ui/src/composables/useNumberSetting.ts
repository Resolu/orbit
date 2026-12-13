/**
 * Inline validation of a numeric Core setting (FORM-003, CUI-1401).
 *
 * The textual value is kept locally so a partially typed or invalid value can
 * be displayed with its error instead of silently clamped; the validated number
 * is the only thing written to the settings draft. The field error is
 * registered on the settings store so the page-level save action stays
 * disabled while the form is invalid.
 */

import { ref, watch } from 'vue'

import { useSettingsStore } from '@/stores/settings'

export interface NumberSettingOptions {
  /** Dotted path of the setting (used as the field-error key). */
  path: string
  /** Current validated value of the draft. */
  get: () => number
  /** Apply a validated value to the draft. */
  apply: (value: number) => void
  min: number
  max: number
  integer: boolean
  /** `true` when the schema lower bound is exclusive (`gt`, not `ge`). */
  exclusiveMin?: boolean
  /** Inline error message shown when the value is invalid. */
  message: string
}

export function useNumberSetting(options: NumberSettingOptions) {
  const settings = useSettingsStore()
  const text = ref(String(options.get()))
  const error = ref('')

  // Resynchronise the text after a load / reset changed the draft value.
  watch(options.get, (value) => {
    if (text.value.trim() === '' || Number(text.value) !== value) text.value = String(value)
  })

  // A load or a reset invalidates any locally typed buffer and its error.
  watch(
    () => settings.revision,
    () => {
      text.value = String(options.get())
      error.value = ''
    },
  )

  function validate(raw: string): void {
    const trimmed = raw.trim()
    const parsed = Number(trimmed)
    const aboveMin = options.exclusiveMin === true ? parsed > options.min : parsed >= options.min
    const valid =
      trimmed !== '' &&
      Number.isFinite(parsed) &&
      aboveMin &&
      parsed <= options.max &&
      (!options.integer || Number.isInteger(parsed))
    if (!valid) {
      error.value = options.message
      settings.setFieldError(options.path, options.message)
      return
    }
    error.value = ''
    settings.setFieldError(options.path, '')
    options.apply(parsed)
  }

  function onInput(value: string): void {
    text.value = value
    validate(value)
  }

  function reset(): void {
    text.value = String(options.get())
    error.value = ''
    settings.setFieldError(options.path, '')
  }

  return { text, error, onInput, reset }
}
