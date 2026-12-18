/**
 * Security audit 11-02 — plugin-provided text is data (SEC-006, CUI-1705).
 *
 * A plugin label, description or notification text is rendered escaped and
 * bounded: it can never alter the shell structure (no injected element, no
 * executed script), and long values are truncated by the design-system
 * components that display them.
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import SidebarItem from '@/components/navigation/SidebarItem.vue'

const HOSTILE = '<script>alert(1)</script><img src=x onerror="alert(2)"><b>bold</b>'

describe('plugin content is inert text (CUI-1705, LAYOUT-010)', () => {
  it('renders a hostile navigation label as text, never as markup', () => {
    const wrapper = mount(SidebarItem, {
      props: { label: HOSTILE, path: '/plugins/demo/view', iconName: 'puzzle' },
    })
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('b').exists()).toBe(false)
    // The whole string is preserved as text and no element was injected.
    expect(wrapper.find('.sidebar-item__label').text()).toBe(HOSTILE)
    expect(wrapper.element.querySelectorAll('*').length).toBeLessThan(10)
  })

  it('renders a hostile badge label as text and keeps the default truncation', () => {
    const wrapper = mount(DsBadge, { props: { label: HOSTILE } })
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('\n')
    // DsBadge's documented default: 20 characters maximum with an ellipsis.
    expect(wrapper.text().length).toBeLessThanOrEqual(20)
    expect(wrapper.text().endsWith('…')).toBe(true)
  })

  it('keeps the full label when truncation is explicitly disabled', () => {
    const wrapper = mount(DsBadge, { props: { label: HOSTILE, truncate: false } })
    expect(wrapper.text()).toBe(HOSTILE)
    expect(wrapper.find('script').exists()).toBe(false)
  })
})
