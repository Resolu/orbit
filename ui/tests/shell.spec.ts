import { flushPromises, mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import { failingFetch, healthyReport, jsonFetch } from './helpers'

const uiRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const readSource = (relative: string) => readFileSync(resolve(uiRoot, relative), 'utf8')

async function mountShell(fetchImpl: typeof fetch = jsonFetch(healthyReport), props = {}) {
  const wrapper = mount(AppShell, { props: { fetchImpl, ...props } })
  await flushPromises()
  return wrapper
}

describe('global shell (LAYOUT-010, CUI-201/202/204)', () => {
  it('renders the structural frame with 48 px header and 240/56 px sidebar tokens', async () => {
    const wrapper = await mountShell()
    expect(wrapper.find('header').exists()).toBe(true)
    expect(wrapper.find('nav').exists()).toBe(true)
    expect(wrapper.find('main').exists()).toBe(true)
    expect(wrapper.find('[role="status"]').exists()).toBe(true)

    const appShellCss = readSource('src/components/AppShell.vue')
    expect(appShellCss).toContain('grid-template-rows: var(--orbit-layout-header-height)')
    const headerCss = readSource('src/components/GlobalHeader.vue')
    expect(headerCss).toContain('height: var(--orbit-layout-header-height)')
    const sidebarCss = readSource('src/components/SidebarFrame.vue')
    expect(sidebarCss).toContain('var(--orbit-layout-sidebar-expanded)')
    expect(sidebarCss).toContain('var(--orbit-layout-sidebar-collapsed)')

    const tokens = readSource('src/styles/tokens.css')
    expect(tokens).toContain('--orbit-layout-header-height: 48px')
    expect(tokens).toContain('--orbit-layout-sidebar-expanded: 240px')
    expect(tokens).toContain('--orbit-layout-sidebar-collapsed: 56px')
  })

  it('never scrolls the shell; only inner zones scroll', async () => {
    const wrapper = await mountShell()
    const shell = wrapper.find('.orbit-shell')
    expect(shell.attributes('style') ?? '').not.toContain('overflow: auto')
    expect(readSource('src/components/AppShell.vue')).toMatch(
      /\.orbit-shell\s*\{[^}]*overflow: hidden/s,
    )
    expect(readSource('src/styles/base.css')).toContain('overflow: hidden')
    expect(wrapper.find('.fade-scroll-area').exists()).toBe(true)
    expect(readSource('src/components/FadeScrollArea.vue')).toContain('overflow-y: auto')
    expect(readSource('src/components/FadeScrollArea.vue')).toContain('linear-gradient')
  })

  it('shows an unknown system status and a predictable skeleton before the first health sample', async () => {
    const pending = (() => new Promise<Response>(() => {})) as unknown as typeof fetch
    const wrapper = await mountShell(pending)
    const status = wrapper.find('[data-status]')
    expect(status.attributes('data-status')).toBe('unknown')
    expect(status.text()).toContain('Unknown')
    expect(wrapper.find('[data-state="loading"]').exists()).toBe(true)
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true)
  })

  it('keeps at most 7 header controls and no destructive action', async () => {
    const wrapper = await mountShell()
    const controls = wrapper.findAll(
      'header button, header a, header input, header select, header [role="button"]',
    )
    expect(controls.length).toBeLessThanOrEqual(7)
    expect(controls.length).toBeGreaterThan(0)
    expect(wrapper.find('header [data-slot="search"]').exists()).toBe(true)
    expect(wrapper.find('header button[disabled]').exists()).toBe(false)
  })

  it('renders exactly one banner, offline taking priority over startup', async () => {
    const offline = await mountShell(failingFetch(), { activatingPlugins: 3 })
    expect(offline.findAll('.transverse-banner')).toHaveLength(1)
    expect(offline.find('.transverse-banner').text()).toContain('Offline — showing cached data')
    expect(offline.find('.transverse-banner button').attributes('disabled')).toBeDefined()
    offline.unmount()

    const startup = await mountShell(jsonFetch(healthyReport), { activatingPlugins: 3 })
    expect(startup.findAll('.transverse-banner')).toHaveLength(1)
    expect(startup.find('.transverse-banner').text()).toContain(
      'Orbit is started — 3 plugins are activating',
    )
    startup.unmount()

    const none = await mountShell(jsonFetch(healthyReport), { activatingPlugins: 0 })
    expect(none.findAll('.transverse-banner')).toHaveLength(0)
  })

  it('exposes tabbable controls with accessible names', async () => {
    const wrapper = await mountShell()
    for (const button of wrapper.findAll('button')) {
      const label = button.attributes('aria-label') ?? button.text()
      expect(
        label.trim().length,
        `button without accessible name: ${button.html()}`,
      ).toBeGreaterThan(0)
      expect(button.attributes('tabindex')).not.toBe('-1')
    }
  })
})
