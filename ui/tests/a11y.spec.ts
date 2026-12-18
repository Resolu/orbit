import { flushPromises, mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { nextTick } from 'vue'
import { describe, expect, it } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import { REDUCED_MOTION_QUERY } from '@/composables/useReducedMotion'
import { TOKENS } from '@/tokens/generated'
import { healthyReport, jsonFetch } from './helpers'

const baseCss = readFileSync('src/styles/base.css', 'utf8')
const tokenValues = TOKENS as unknown as Record<string, string | number>
const token = (key: string): string => String(tokenValues[key])

async function mountShell(fetchImpl: typeof fetch = jsonFetch(healthyReport)) {
  const wrapper = mount(AppShell, { props: { fetchImpl } })
  await flushPromises()
  return wrapper
}

/** Emulate the media query and keep handlers so a runtime change can be tested. */
function stubMatchMedia(initial: boolean) {
  const original = window.matchMedia
  type Listener = (event: MediaQueryListEvent) => void
  const listeners = new Set<Listener>()
  const state = { matches: initial }
  const media = {
    get matches() {
      return state.matches
    },
    media: REDUCED_MOTION_QUERY,
    onchange: null,
    addEventListener: (_type: string, listener: Listener) => listeners.add(listener),
    removeEventListener: (_type: string, listener: Listener) => listeners.delete(listener),
    addListener: (listener: Listener) => listeners.add(listener),
    removeListener: (listener: Listener) => listeners.delete(listener),
    dispatchEvent: () => true,
  } as unknown as MediaQueryList

  window.matchMedia = ((query: string) =>
    query === REDUCED_MOTION_QUERY ? media : original(query)) as typeof window.matchMedia

  return {
    emit(next: boolean) {
      state.matches = next
      const event = { matches: next, media: REDUCED_MOTION_QUERY } as MediaQueryListEvent
      for (const listener of listeners) listener(event)
    },
    restore() {
      window.matchMedia = original
    },
  }
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((index) => {
    const value = parseInt(hex.slice(index, index + 2), 16) / 255
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * channels[0]! + 0.7152 * channels[1]! + 0.0722 * channels[2]!
}

function contrast(foreground: string, background: string): number {
  const [lighter = 0, darker = 0] = [luminance(foreground), luminance(background)].sort(
    (a, b) => b - a,
  )
  return (lighter + 0.05) / (darker + 0.05)
}

describe('accessibility (CUI-1801..1811, A11Y-001..014)', () => {
  it('exposes header, navigation, main and status landmarks with names', async () => {
    const wrapper = await mountShell()
    expect(wrapper.findAll('header')).toHaveLength(1)
    expect(wrapper.find('nav[aria-label="Main navigation"]').exists()).toBe(true)
    expect(wrapper.find('main[aria-label="Main content"]').exists()).toBe(true)
    expect(wrapper.find('[role="status"]').exists()).toBe(true)
    expect(wrapper.find('[aria-live="polite"]').exists()).toBe(true)
  })

  it('keeps the 2 px semantic focus ring reachable on every shell control', async () => {
    const wrapper = await mountShell()
    for (const button of wrapper.findAll('button')) {
      expect(button.attributes('tabindex')).not.toBe('-1')
      expect((button.attributes('aria-label') ?? button.text()).trim().length).toBeGreaterThan(0)
    }
    expect(baseCss).toMatch(/:focus-visible\s*\{[^}]*outline:\s*var\(--orbit-border-width-thick\)/s)
    expect(baseCss).toContain('var(--orbit-color-border-focus)')
    expect(token('border.width.thick')).toBe('2px')
    expect(token('color.semantic.border.focus')).toMatch(/^#[0-9A-F]{6}$/)
    expect(baseCss).not.toMatch(/outline:\s*(none|0)/)
  })

  it('honours prefers-reduced-motion with an emulated media query and runtime change', async () => {
    expect(baseCss).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*\{/)
    expect(baseCss).toContain('animation: none !important')
    expect(baseCss).toContain("[data-reduced-motion='true']")

    const media = stubMatchMedia(true)
    try {
      const wrapper = await mountShell()
      expect(wrapper.find('.orbit-shell').attributes('data-reduced-motion')).toBe('true')
      media.emit(false)
      await nextTick()
      expect(wrapper.find('.orbit-shell').attributes('data-reduced-motion')).toBe('false')
      media.emit(true)
      await nextTick()
      expect(wrapper.find('.orbit-shell').attributes('data-reduced-motion')).toBe('true')
    } finally {
      media.restore()
    }
  })

  it('respects contrast minima of the semantic tokens (A11Y-001/002)', () => {
    const background = token('color.semantic.background.primary')
    const textTokens = ['text.primary', 'text.secondary', 'text.muted']
    for (const name of textTokens) {
      expect(contrast(token(`color.semantic.${name}`), background)).toBeGreaterThanOrEqual(4.5)
    }
    const indicators = [
      'border.focus',
      'action.focusRing',
      'feedback.warning.fg',
      'feedback.info.fg',
      'feedback.error.fg',
    ]
    for (const name of indicators) {
      expect(contrast(token(`color.semantic.${name}`), background)).toBeGreaterThanOrEqual(3)
    }
    expect(token('color.semantic.text.disabled')).toBeTruthy()
  })
})
