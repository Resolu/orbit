import { readFileSync } from 'node:fs'

import { mount } from '@vue/test-utils'
import { defineComponent, nextTick, ref } from 'vue'
import { describe, expect, it } from 'vitest'

import DsDropdownButton from '@/components/ds/buttons/DsDropdownButton.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'

describe('side panel (LAYOUT-013, A11Y-016)', () => {
  it('resizes with the keyboard, clamps to the token range and resets on double-click', async () => {
    const wrapper = mount(DsSidePanel, {
      attachTo: document.body,
      props: { open: true, title: 'Execution detail' },
    })
    const handle = wrapper.find('[role="separator"]')
    expect(handle.attributes('aria-valuenow')).toBe('320')
    expect(handle.attributes('aria-valuemin')).toBe('280')
    expect(handle.attributes('aria-valuemax')).toBe('480')
    expect(handle.attributes('aria-valuetext')).toBe('320px')

    await handle.trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.emitted('update:width')?.[0]).toEqual([336])
    await handle.trigger('keydown', { key: 'Home' })
    expect(wrapper.emitted('update:width')?.at(-1)).toEqual([280])
    await handle.trigger('keydown', { key: 'End' })
    expect(wrapper.emitted('update:width')?.at(-1)).toEqual([480])

    await handle.trigger('dblclick')
    expect(wrapper.emitted('update:width')?.at(-1)).toEqual([320])
  })

  it('restores and clamps the persisted width', async () => {
    window.localStorage.setItem('orbit.sidePanel.width', '999')
    const wrapper = mount(DsSidePanel, {
      props: { open: true, title: 'Panel' },
    })
    await nextTick()
    expect(wrapper.find('[role="separator"]').attributes('aria-valuenow')).toBe('480')
    expect(window.localStorage.getItem('orbit.sidePanel.width')).toBe('480')
  })

  it('closes on Escape and renders the overlay variant', async () => {
    const wrapper = mount(DsSidePanel, {
      attachTo: document.body,
      props: { open: true, title: 'Panel', overlay: true },
    })
    expect(wrapper.find('.ds-side-panel__overlay').exists()).toBe(true)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.emitted('close')).toHaveLength(1)
  })
})

describe('Escape cascade (KEYB-004)', () => {
  it('closes only the topmost overlay per press', async () => {
    const Harness = defineComponent({
      components: { DsSidePanel, DsDropdownButton },
      setup() {
        const panel = ref(true)
        const items = [{ id: 'a', label: 'Action A' }]
        return { panel, items }
      },
      template: `
        <div>
          <DsSidePanel :open="panel" title="Panel" @close="panel = false">
            <DsDropdownButton label="More" :items="items" />
          </DsSidePanel>
        </div>
      `,
    })
    const wrapper = mount(Harness, { attachTo: document.body })
    const trigger = wrapper.find('.ds-dropdown-button button')
    await trigger.trigger('keydown', { key: 'ArrowDown' })
    await nextTick()
    expect(wrapper.find('[role="menu"]').exists()).toBe(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    await nextTick()
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(wrapper.find('.ds-side-panel').exists()).toBe(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.find('.ds-side-panel').exists()).toBe(false)
  })
})

describe('reduced motion (ANIM-002)', () => {
  it('disables every component transition and animation', () => {
    const css = readFileSync('src/styles/ds.css', 'utf8')
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*\{/)
    const block = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce)'))
    expect(block).toContain('transition: none')
    expect(block).toContain('animation: none')
  })
})
