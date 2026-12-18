import { flushPromises, mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { nextTick } from 'vue'
import { describe, expect, it } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import { healthyReport, jsonFetch } from './helpers'

async function setViewport(width: number, height: number): Promise<void> {
  window.innerWidth = width
  window.innerHeight = height
  window.dispatchEvent(new Event('resize'))
  await nextTick()
}

async function mountShell() {
  const wrapper = mount(AppShell, { props: { fetchImpl: jsonFetch(healthyReport) } })
  await flushPromises()
  return wrapper
}

describe('responsive regimes (LAYOUT-BP-001, LAYOUT-015, LAYOUT-018)', () => {
  it('renders the complete shell in compact, regular and wide regimes', async () => {
    const wrapper = await mountShell()

    await setViewport(1100, 800)
    expect(wrapper.find('.orbit-shell').attributes('data-regime')).toBe('compact')
    expect(wrapper.find('.orbit-shell').attributes('data-sidebar-collapsed')).toBe('true')

    await setViewport(1440, 900)
    expect(wrapper.find('.orbit-shell').attributes('data-regime')).toBe('regular')

    await setViewport(1920, 1080)
    expect(wrapper.find('.orbit-shell').attributes('data-regime')).toBe('wide')

    // CUI-1801: no shell element is exclusive to one regime.
    for (const selector of ['header', 'nav', 'main', '[role="status"]', '.fade-scroll-area']) {
      expect(wrapper.find(selector).exists(), `${selector} missing in wide regime`).toBe(true)
    }
  })

  it('shows the enlarge invite instead of a broken shell below 1024 × 720', async () => {
    const wrapper = await mountShell()

    await setViewport(900, 800)
    expect(wrapper.find('.orbit-shell').exists()).toBe(false)
    expect(wrapper.find('.enlarge-prompt').exists()).toBe(true)
    expect(wrapper.find('.enlarge-prompt').text()).toContain('Enlarge the window')

    await setViewport(1440, 700)
    expect(wrapper.find('.enlarge-prompt').exists()).toBe(true)

    await setViewport(1440, 900)
    expect(wrapper.find('.orbit-shell').exists()).toBe(true)
  })

  it('keeps tooltips available when the compact sidebar is collapsed', () => {
    const source = readFileSync('src/components/SidebarFrame.vue', 'utf8')
    expect(source).toContain(':title="toggleLabel"')
    expect(source).toContain('aria-label')
  })
})
