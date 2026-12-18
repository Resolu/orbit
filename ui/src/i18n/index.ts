import { en, type TranslationKey } from './en'

export type { TranslationKey }

/** Interpolate `{name}` placeholders (I18N-003). Unknown keys fail loudly in dev. */
export function translate(
  key: TranslationKey,
  values: Record<string, string | number> = {},
): string {
  const template = en[key]
  if (template === undefined) {
    throw new Error(`Missing translation: ${key}`)
  }
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = values[name]
    return value === undefined ? match : String(value)
  })
}

export const t = translate
