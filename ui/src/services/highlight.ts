/**
 * SEARCH-004 direct-navigation highlight: scroll to the target, flash its
 * background for 1.5 s and leave a selection marker. Pages opt in by
 * rendering `data-search-target="<targetId>"`.
 */
export const SEARCH_HIGHLIGHT_CLASS = 'orbit-search-highlight'
export const SEARCH_SELECTED_CLASS = 'orbit-search-selected'
export const HIGHLIGHT_DURATION_MS = 1500

function escapeAttribute(value: string): string {
  return value.replace(/\\/g, '\\\\').replace(/"/g, '\\"')
}

export interface HighlightRoot {
  querySelector(selectors: string): Element | null
}

export interface HighlightOptions {
  root?: HighlightRoot
  durationMs?: number
}

/**
 * Returns the highlighted element, or `null` when the target is not mounted
 * yet. Callers may retry after `nextTick`; the flash timer is independent.
 */
export function highlightTarget(targetId: string, options: HighlightOptions = {}): Element | null {
  const root = options.root ?? document
  const element = root.querySelector(`[data-search-target="${escapeAttribute(targetId)}"]`)
  if (element === null) return null
  element.classList.add(SEARCH_HIGHLIGHT_CLASS)
  element.classList.add(SEARCH_SELECTED_CLASS)
  if (typeof element.scrollIntoView === 'function') {
    element.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
  const duration = options.durationMs ?? HIGHLIGHT_DURATION_MS
  globalThis.setTimeout?.(() => {
    element.classList.remove(SEARCH_HIGHLIGHT_CLASS)
  }, duration)
  return element
}
