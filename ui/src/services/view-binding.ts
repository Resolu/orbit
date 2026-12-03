/**
 * Pure resolution of the descriptor data bindings (03-06 §4).
 *
 * A binding path is **only** a chain of keys and integer indices — there is
 * no expression grammar, no evaluation, no DOM access (SEC-006): the
 * resolution is a read of `state` / `payloads` validated by the schema.
 * An absent value falls back to the `fallback_key` translation when given,
 * otherwise to an empty string — never the raw serialisation of code.
 */
import type { ViewI18nCatalog } from '@/services/view-i18n'
import { resolveKey } from '@/services/view-i18n'
import type { ViewDataPathBinding } from '@/types/view-descriptor'

export interface BindingContext {
  state: Readonly<Record<string, unknown>>
  payloads: Readonly<Record<string, unknown>>
  catalog: ViewI18nCatalog
}

/** Grammar-safe read of `state.key.sub[0]` — validated upstream. */
export function readDataPath(root: Readonly<Record<string, unknown>>, path: string): unknown {
  const segments = path.split('.')
  let current: unknown = root
  for (const segment of segments) {
    const bracket = segment.indexOf('[')
    if (bracket >= 0) {
      const key = segment.slice(0, bracket)
      if (key.length > 0) {
        if (typeof current !== 'object' || current === null) return undefined
        current = (current as Record<string, unknown>)[key]
      }
      const indices = segment.slice(bracket).match(/\[(\d+)\]/g) ?? []
      for (const index of indices) {
        if (!Array.isArray(current)) return undefined
        current = current[Number(index.slice(1, -1))]
      }
    } else {
      if (typeof current !== 'object' || current === null) return undefined
      current = (current as Record<string, unknown>)[segment]
    }
  }
  return current
}

function formatNumber(value: number, integer: boolean): string {
  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits: integer ? 0 : 6,
  }).format(value)
}

/** Apply the optional `format` of a binding (03-06 §4.2). */
export function formatBoundValue(value: unknown, binding: ViewDataPathBinding): string {
  if (value === null || value === undefined) return ''
  switch (binding.format ?? 'text') {
    case 'integer':
      return typeof value === 'number' && Number.isFinite(value) ? formatNumber(value, true) : ''
    case 'number':
      return typeof value === 'number' && Number.isFinite(value) ? formatNumber(value, false) : ''
    case 'boolean':
      return typeof value === 'boolean' ? String(value) : ''
    case 'state':
      return typeof value === 'string' ? value : ''
    case 'iso8601':
      return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value)
        ? value
        : ''
    case 'text':
    default:
      return typeof value === 'string' ? value : String(value)
  }
}

/** Resolve one data binding with the fallback semantics of 03-06 §4.2. */
export function resolveBinding(binding: ViewDataPathBinding, context: BindingContext): string {
  const root = binding.source === 'payload' ? context.payloads : context.state
  const raw = readDataPath(root, binding.path)
  const formatted = formatBoundValue(raw, binding)
  if (formatted === '' && binding.fallback_key !== undefined) {
    return resolveKey(context.catalog, binding.fallback_key)
  }
  return formatted
}

/** Resolve a full binding context against the descriptor payload surface. */
export function readPayloadValue(
  payloads: Readonly<Record<string, unknown>>,
  invocationId: string,
  path: string,
): unknown {
  const payload = payloads[invocationId]
  if (typeof payload !== 'object' || payload === null) return undefined
  return readDataPath(payload as Record<string, unknown>, path)
}
