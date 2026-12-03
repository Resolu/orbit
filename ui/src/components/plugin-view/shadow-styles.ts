/**
 * Style isolation of the plugin-view Shadow DOM (DEC-J02, PLUGIN-ISO-001).
 *
 * The descriptor contains no CSS at all: the Host renders its own Core
 * components inside the shadow root, so the Host styles (tokens, base, ds)
 * are adopted into the shadow root — and nothing else. A plugin style can
 * never leak out (the shadow boundary blocks it), and a Host style never
 * bleeds in except through these adopted sheets.
 *
 * `adoptedStyleSheets` is used when available; otherwise equivalent
 * `<style>` elements are appended inside the shadow root (still scoped:
 * the boundary remains, PLUGIN-ISO-006).
 */

/** Layout styles of the view shadow tree (Host-owned, not plugin CSS). */
export const PLUGIN_VIEW_SHADOW_CSS = `
:host {
  display: block;
  color: var(--orbit-color-text-primary, inherit);
}
.pv-stack {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4, 16px);
}
`

function sheetText(sheet: CSSStyleSheet): string {
  try {
    const rules = sheet.cssRules
    const parts: string[] = []
    for (let index = 0; index < rules.length; index += 1) {
      const rule = rules[index]
      if (rule !== undefined) parts.push(rule.cssText)
    }
    return parts.join('\n')
  } catch {
    // Cross-origin sheet: unreadable, skipped (nothing of the plugin leaks).
    return ''
  }
}

/**
 * Copy the Host stylesheets into the shadow root. Returns the number of
 * adopted sheets (diagnostics/tests). Never touches the document itself.
 */
export function adoptHostStyles(shadow: ShadowRoot): number {
  const collected: string[] = [PLUGIN_VIEW_SHADOW_CSS]
  let sheets = 0
  for (const sheet of Array.from(document.styleSheets)) {
    const text = sheetText(sheet)
    if (text.length > 0) {
      collected.push(text)
      sheets += 1
    }
  }
  const adopted = 'adoptedStyleSheets' in shadow && Array.isArray(shadow.adoptedStyleSheets)
  if (adopted && typeof CSSStyleSheet === 'function') {
    const combined = new CSSStyleSheet()
    combined.replaceSync(collected.join('\n'))
    shadow.adoptedStyleSheets = [...shadow.adoptedStyleSheets, combined]
    return sheets
  }
  const style = document.createElement('style')
  style.textContent = collected.join('\n')
  shadow.appendChild(style)
  return sheets
}
