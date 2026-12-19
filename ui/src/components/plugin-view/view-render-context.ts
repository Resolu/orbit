/**
 * Render context handed by `PluginViewHost` to `ViewNodeRenderer`
 * (03-06 §4). Everything a descriptor node can express is resolved here —
 * bindings, i18n keys, booleans — so the renderer stays a pure mapping of
 * closed node types onto Core components. A missing key or value is a
 * **confined render error**: the node zone shows a localized placeholder,
 * the rest of the view stays intact and the raw key is never displayed.
 *
 * The context reads the live descriptor through getters, so the reactive
 * scope of the caller is preserved (targeted refresh, CUI-207).
 */
import { inject, provide } from 'vue'

import { readDataPath, resolveBinding } from '@/services/view-binding'
import type { ViewI18nCatalog } from '@/services/view-i18n'
import { resolveKey, resolveTextParams } from '@/services/view-i18n'
import type {
  ViewBoolSource,
  ViewConfirm,
  ViewLocalizedText,
  ViewTextSource,
  ViewValueSource,
} from '@/types/view-descriptor'

export type ResolvedText = { ok: true; text: string } | { ok: false }

export interface ViewRenderContext {
  /** Live `state` of the descriptor (never written by an event payload). */
  state(): Readonly<Record<string, unknown>>
  /** Live `payloads` of the descriptor, keyed by invocation id. */
  payloads(): Readonly<Record<string, unknown>>
  /** Live plugin i18n catalogue for the descriptor locale. */
  catalog(): ViewI18nCatalog
  /** Resolve a `valueSource` to its raw JSON value (literal or binding). */
  resolveValue(source: ViewValueSource): unknown
  /** Resolve a `boolSource` (literal or binding strictly equal to `true`). */
  resolveBool(source: ViewBoolSource): boolean
  /** Resolve a `textSource` (localized key or formatted binding). */
  resolveText(text: ViewTextSource): ResolvedText
  /**
   * Resolve an action id declared in `actions` (closed set, validated
   * upstream). `args` are extra named values (editable form submission) merged
   * over the descriptor-declared args; `confirm` overrides the action
   * confirmation (form `submit.confirm`, 15-08 §2.6).
   */
  runAction(actionId: string, args?: Record<string, unknown>, confirm?: ViewConfirm): void
  /** Whether an action is currently in flight (button loading, no double click). */
  isActionRunning(actionId: string): boolean
  /** Localized fallback of the Host for a confined render error. */
  readonly confinedErrorText: string
}

export const VIEW_RENDER_CONTEXT_KEY = 'plugin-view-render-context'

function isLocalizedText(text: ViewTextSource): text is ViewLocalizedText {
  return typeof (text as ViewLocalizedText).key === 'string'
}

/** Build the resolution helpers over the live descriptor getters. */
export function createViewRenderContext(options: {
  state: () => Readonly<Record<string, unknown>>
  payloads: () => Readonly<Record<string, unknown>>
  catalog: () => ViewI18nCatalog
  runAction: (
    actionId: string,
    args?: Record<string, unknown>,
    confirm?: ViewConfirm,
  ) => void
  isActionRunning?: (actionId: string) => boolean
  confinedErrorText: string
}): ViewRenderContext {
  function root(source: 'state' | 'payload'): Readonly<Record<string, unknown>> {
    return source === 'payload' ? options.payloads() : options.state()
  }

  function resolveValue(source: ViewValueSource): unknown {
    if (source.kind === 'literal') return source.value
    return readDataPath(root(source.binding.source), source.binding.path)
  }

  function resolveBool(source: ViewBoolSource): boolean {
    if (source.kind === 'literal') return source.value
    return readDataPath(root(source.binding.source), source.binding.path) === true
  }

  function resolveLocalized(text: ViewLocalizedText): ResolvedText {
    try {
      const params = resolveTextParams(text, resolveValue)
      return { ok: true, text: resolveKey(options.catalog(), text.key, params) }
    } catch {
      return { ok: false }
    }
  }

  function resolveText(text: ViewTextSource): ResolvedText {
    if (isLocalizedText(text)) return resolveLocalized(text)
    try {
      return {
        ok: true,
        text: resolveBinding(text, {
          state: options.state(),
          payloads: options.payloads(),
          catalog: options.catalog(),
        }),
      }
    } catch {
      return { ok: false }
    }
  }

  return {
    state: options.state,
    payloads: options.payloads,
    catalog: options.catalog,
    resolveValue,
    resolveBool,
    resolveText,
    runAction: options.runAction,
    isActionRunning: options.isActionRunning ?? (() => false),
    confinedErrorText: options.confinedErrorText,
  }
}

/** Provide the context for a view subtree. */
export function provideViewRenderContext(context: ViewRenderContext): void {
  provide(VIEW_RENDER_CONTEXT_KEY, context)
}

/** Read the context inside a node renderer; absent context is a programming error. */
export function useViewRenderContext(): ViewRenderContext {
  const context = inject<ViewRenderContext | null>(VIEW_RENDER_CONTEXT_KEY, null)
  if (context === null) {
    throw new Error('ViewNodeRenderer used outside of PluginViewHost (no render context).')
  }
  return context
}

export type { ViewI18nCatalog }
