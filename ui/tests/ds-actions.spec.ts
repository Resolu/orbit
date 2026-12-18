import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsDropdownButton from '@/components/ds/buttons/DsDropdownButton.vue'
import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsSplitButton from '@/components/ds/buttons/DsSplitButton.vue'
import { icon, ICON_SIZES } from '@/icons/registry'

afterEach(() => {
  vi.useRealTimers()
})

describe('buttons', () => {
  it('emits click and keeps its label while loading', async () => {
    const wrapper = mount(DsButton, { props: { variant: 'primary' }, slots: { default: 'Deploy' } })
    await wrapper.trigger('click')
    expect(wrapper.emitted('click')).toHaveLength(1)

    await wrapper.setProps({ loading: true })
    expect(wrapper.text()).toContain('Deploy')
    expect(wrapper.attributes('aria-busy')).toBe('true')
    expect(wrapper.attributes('aria-disabled')).toBe('true')
    await wrapper.trigger('click')
    expect(wrapper.emitted('click')).toHaveLength(1)
    expect(wrapper.find('.ds-button__spinner').exists()).toBe(true)
  })

  it('exposes a disabled button through the native attribute', () => {
    const wrapper = mount(DsButton, { props: { disabled: true }, slots: { default: 'Off' } })
    expect(wrapper.attributes('disabled')).toBeDefined()
  })

  it('gives every icon button an accessible name and a delayed tooltip', async () => {
    vi.useFakeTimers()
    const wrapper = mount(DsIconButton, {
      attachTo: document.body,
      props: { label: 'Copy identifier' },
      slots: { default: () => 'icon' },
    })
    const button = wrapper.find('button')
    expect(button.attributes('aria-label')).toBe('Copy identifier')

    await wrapper.find('.ds-tooltip-trigger').trigger('mouseenter')
    expect(wrapper.find('[role="tooltip"]').exists()).toBe(false)
    vi.advanceTimersByTime(299)
    await nextTick()
    expect(wrapper.find('[role="tooltip"]').exists()).toBe(false)
    vi.advanceTimersByTime(1)
    await nextTick()
    expect(wrapper.find('[role="tooltip"]').text()).toContain('Copy identifier')
  })

  it('keeps a split button to one tab stop and opens the menu from the chevron', async () => {
    vi.useFakeTimers()
    const items = [{ id: 'a', label: 'Action A' }]
    const wrapper = mount(DsSplitButton, {
      attachTo: document.body,
      props: { label: 'Deploy', items },
    })
    const main = wrapper.find('.ds-split-button__main')
    const chevron = wrapper.find('.ds-split-button__chevron')
    expect(main.attributes('tabindex')).toBeUndefined()
    expect(chevron.attributes('tabindex')).toBe('-1')

    await main.trigger('keydown', { key: 'ArrowRight' })
    expect(document.activeElement).toBe(chevron.element)
    await chevron.trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(wrapper.find('[role="menu"]').exists()).toBe(true)
  })

  it('opens a dropdown menu on ArrowDown and closes it with Escape', async () => {
    const items = [{ id: 'a', label: 'Action A' }]
    const wrapper = mount(DsDropdownButton, { props: { label: 'More', items } })
    await wrapper.find('button').trigger('keydown', { key: 'ArrowDown' })
    await nextTick()
    expect(wrapper.find('[role="menu"]').exists()).toBe(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(wrapper.emitted('select')).toBeUndefined()
  })

  it('implements the segmented control as an exclusive radiogroup', async () => {
    const wrapper = mount(DsSegmented, {
      props: {
        modelValue: 'all',
        options: [
          { value: 'all', label: 'All' },
          { value: 'active', label: 'Active' },
          { value: 'failed', label: 'Failed' },
        ],
      },
    })
    expect(wrapper.attributes('role')).toBe('radiogroup')
    const radios = wrapper.findAll('[role="radio"]')
    expect(radios).toHaveLength(3)
    expect(radios[0]?.attributes('aria-checked')).toBe('true')
    expect(radios[0]?.attributes('tabindex')).toBe('0')
    expect(radios[1]?.attributes('tabindex')).toBe('-1')

    await radios[0]?.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['active'])
  })

  it('renders the standard icon sizes only', () => {
    expect(ICON_SIZES).toEqual({ sm: 16, md: 20, lg: 24, xl: 32 })
    expect(icon('check')).toBeTruthy()
  })
})
