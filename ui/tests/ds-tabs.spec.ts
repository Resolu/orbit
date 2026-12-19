/**
 * DsTabs (navigation.md §4, TAB-001..004): complete ARIA tab pattern,
 * roving tabindex, keyboard navigation and a single mounted panel.
 */
import { mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { describe, expect, it } from 'vitest'

import DsTabs from '@/components/ds/navigation/DsTabs.vue'
import type { TabItem } from '@/components/ds/types'

const items: TabItem[] = [
  { id: 'history', label: 'History' },
  { id: 'config', label: 'Configuration' },
  { id: 'errors', label: 'Errors', error: true },
]

/** Test host: exercises the scoped slot exactly like the descriptor renderer. */
const Host = defineComponent({
  props: {
    items: { type: Array as () => TabItem[], required: true },
    initial: { type: String, default: '' },
    variant: { type: String as () => 'underline' | 'pills', default: 'underline' },
  },
  setup(props) {
    const active = ref(props.initial)
    return () =>
      h(
        DsTabs,
        {
          items: props.items,
          variant: props.variant,
          modelValue: active.value,
          'onUpdate:modelValue': (value: string) => {
            active.value = value
          },
        },
        {
          default: ({ active: id }: { active: string }) => h('p', { class: 'panel' }, id),
        },
      )
  },
})

function mountTabs(props: Record<string, unknown> = {}) {
  return mount(Host, { props: { items, ...props }, attachTo: document.body })
}

describe('DsTabs', () => {
  it('renders the complete tablist/tab/tabpanel pattern', () => {
    const wrapper = mountTabs()
    const tabs = wrapper.findAll('[role="tab"]')
    expect(wrapper.find('[role="tablist"]').exists()).toBe(true)
    expect(tabs).toHaveLength(3)
    expect(wrapper.find('[role="tabpanel"]').exists()).toBe(true)
    expect(tabs[0]?.attributes('aria-selected')).toBe('true')
    expect(tabs[1]?.attributes('aria-selected')).toBe('false')
    expect(tabs[0]?.attributes('tabindex')).toBe('0')
    expect(tabs[1]?.attributes('tabindex')).toBe('-1')
    expect(wrapper.find('[role="tabpanel"]').attributes('aria-labelledby')).toBe(
      tabs[0]?.attributes('id'),
    )
    expect(wrapper.find('[role="tabpanel"]').attributes('id')).toBe(
      tabs[0]?.attributes('aria-controls'),
    )
    wrapper.unmount()
  })

  it('mounts only the selected panel and switches on click', async () => {
    const wrapper = mountTabs()
    expect(wrapper.find('.panel').text()).toBe('history')
    await wrapper.findAll('[role="tab"]')[1]?.trigger('click')
    expect(wrapper.find('.panel').text()).toBe('config')
    expect(wrapper.findAll('[role="tab"]')[1]?.attributes('aria-selected')).toBe('true')
    // Only one panel exists at a time (the inactive content is not mounted).
    expect(wrapper.findAll('[role="tabpanel"]')).toHaveLength(1)
    wrapper.unmount()
  })

  it('emits the selected id', async () => {
    const wrapper = mount(DsTabs, {
      props: { items },
      slots: { default: '<p class="panel">static</p>' },
    })
    await wrapper.findAll('[role="tab"]')[1]?.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['config'])
    wrapper.unmount()
  })

  it('moves the focus and activates with arrows, Home and End', async () => {
    const wrapper = mountTabs({ initial: 'history' })
    const tablist = wrapper.find('[role="tablist"]')
    await tablist.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.find('.panel').text()).toBe('config')
    expect(document.activeElement).toBe(wrapper.findAll('[role="tab"]')[1]?.element)

    await tablist.trigger('keydown', { key: 'End' })
    expect(wrapper.find('.panel').text()).toBe('errors')

    await tablist.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.find('.panel').text()).toBe('history')

    await tablist.trigger('keydown', { key: 'Home' })
    expect(wrapper.find('.panel').text()).toBe('history')

    await tablist.trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.find('.panel').text()).toBe('errors')
    wrapper.unmount()
  })

  it('skips disabled tabs and never activates them', async () => {
    const wrapper = mountTabs({
      items: [
        { id: 'a', label: 'A' },
        { id: 'b', label: 'B', disabled: true },
        { id: 'c', label: 'C' },
      ],
    })
    await wrapper.find('[role="tablist"]').trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.find('.panel').text()).toBe('c')
    await wrapper.find('[role="tablist"]').trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.find('.panel').text()).toBe('a')
    wrapper.unmount()
  })

  it('keeps ids unique across instances of the same app', () => {
    const wrapper = mount(
      defineComponent({ setup: () => () => h('div', [h(DsTabs, { items }), h(DsTabs, { items })]) }),
    )
    const ids = wrapper.findAll('[role="tab"]').map((tab) => tab.attributes('id'))
    expect(ids).toHaveLength(6)
    expect(new Set(ids).size).toBe(ids.length)
    wrapper.unmount()
  })

  it('supports the pills variant and keeps the error glyph with a text label', () => {
    const wrapper = mountTabs({ variant: 'pills' })
    expect(wrapper.find('.ds-tabs').classes()).toContain('ds-tabs--pills')
    const errorTab = wrapper.findAll('[role="tab"]')[2]
    expect(errorTab?.find('.ds-tabs__error').exists()).toBe(true)
    expect(errorTab?.text()).toContain('Errors')
    wrapper.unmount()
  })
})
