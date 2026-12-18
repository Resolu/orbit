/**
 * KEYB-001/003 shortcut notation.
 *
 * The canonical table is written with neutral tokens (`mod+k`, `g d`). The
 * display adapts to the platform once, here, so menus, tooltips and the help
 * screen never disagree.
 */

const MAC_PATTERN = /mac|iphone|ipad|ipod/i

const LABELS: Readonly<Record<string, string>> = {
  mod: 'Ctrl',
  shift: 'Shift',
  alt: 'Alt',
  escape: 'Esc',
  enter: 'Enter',
  space: 'Space',
  tab: 'Tab',
  up: '↑',
  down: '↓',
  left: '←',
  right: '→',
  home: 'Home',
  end: 'End',
}

export function isMacPlatform(
  source: Pick<Navigator, 'platform' | 'userAgent'> | undefined = globalThis.navigator,
): boolean {
  if (!source) return false
  return MAC_PATTERN.test(source.platform) || MAC_PATTERN.test(source.userAgent)
}

/**
 * Render a canonical shortcut for humans (`mod+k` → `⌘K` on macOS,
 * `Ctrl+K` elsewhere; `g d` stays a two-step sequence).
 */
export function formatShortcut(keys: string, mac = isMacPlatform()): string {
  return keys
    .split(' ')
    .map((step) =>
      step
        .split('+')
        .map((token) => {
          const normalized = token.toLowerCase()
          if (normalized === 'mod') return mac ? '⌘' : 'Ctrl'
          return LABELS[normalized] ?? token.toUpperCase()
        })
        .join(mac ? '' : '+'),
    )
    .join(' ')
}

/** `aria-keyshortcuts` value for a canonical shortcut (`Control+K Meta+K`). */
export function shortcutAria(keys: string): string {
  const tokens = keys.split(/[ +]/).filter(Boolean)
  return tokens
    .map((token) => {
      const normalized = token.toLowerCase()
      if (normalized === 'mod') return 'Control Meta'
      if (normalized === 'escape') return 'Escape'
      if (normalized === 'space') return 'Space'
      if (normalized === 'enter') return 'Enter'
      if (normalized === 'tab') return 'Tab'
      return token.length === 1 ? token.toUpperCase() : token.replace(/^\w/, (c) => c.toUpperCase())
    })
    .join(' ')
}
