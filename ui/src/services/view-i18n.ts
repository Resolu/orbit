/**
 * Resolution of the descriptor i18n keys (03-06 §4.3, I18N-001).
 *
 * Every human-facing string of a descriptor is a key resolved in the
 * plugin's own catalogue (`assets/i18n/<locale>.json`, served by the Core
 * contract of prompt 04-07). A missing key is a **render error confined to
 * the view zone** (03-06 §4.3) — never the display of the raw key.
 */
import type { ViewLocalizedText, ViewValueSource } from '@/types/view-descriptor'

/** Plugin catalogue: `key → rendered string` for one locale. */
export type ViewI18nCatalog = Readonly<Record<string, string>>

/** Error thrown when a key (or a parameter) cannot be resolved. */
export class ViewI18nError extends Error {
  readonly key: string

  constructor(key: string, message: string) {
    super(message)
    this.name = 'ViewI18nError'
    this.key = key
  }
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  return String(value)
}

/**
 * Resolve one key with optional parameters against the catalogue.
 * The `count` parameter drives the pluralised lookup `<key>.plural` /
 * `<key>` (I18n.t convention of the SDK, 03-01).
 */
export function resolveKey(
  catalog: ViewI18nCatalog,
  key: string,
  params: Record<string, string | number> = {},
): string {
  const count = params['count']
  let template: string | undefined
  if (typeof count === 'number') {
    if (count !== 1) template = catalog[`${key}.plural`]
  }
  if (template === undefined) template = catalog[key]
  if (template === undefined) {
    throw new ViewI18nError(
      key,
      `Missing i18n key "${key}" in the plugin catalogue (confined render error).`,
    )
  }
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = params[name]
    return value === undefined ? match : String(value)
  })
}

/** Resolve the parameters of a `localizedText` node against the bindings. */
export function resolveTextParams(
  text: ViewLocalizedText,
  resolveValue: (source: ViewValueSource) => unknown,
): Record<string, string | number> {
  const params: Record<string, string | number> = {}
  for (const [name, source] of Object.entries(text.params ?? {})) {
    const value = resolveValue(source)
    if (typeof value === 'number') params[name] = value
    else if (typeof value === 'boolean') params[name] = String(value)
    else if (typeof value === 'string') params[name] = value
    else params[name] = formatValue(value)
  }
  return params
}
