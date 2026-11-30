import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsCheckbox from '@/components/ds/forms/DsCheckbox.vue'
import DsDatePicker from '@/components/ds/forms/DsDatePicker.vue'
import DsMultiSelect from '@/components/ds/forms/DsMultiSelect.vue'
import DsRadioGroup from '@/components/ds/forms/DsRadioGroup.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSelect from '@/components/ds/forms/DsSelect.vue'
import DsSlider from '@/components/ds/forms/DsSlider.vue'
import DsTextInput from '@/components/ds/forms/DsTextInput.vue'
import DsToggle from '@/components/ds/forms/DsToggle.vue'

afterEach(() => {
  vi.useRealTimers()
})

const options = [
  { value: 'alpha', label: 'Alpha' },
  { value: 'beta', label: 'Beta' },
  { value: 'gamma', label: 'Gamma' },
]

describe('forms — accessible names and keyboard operation', () => {
  it('links label, hint and error to the text input', () => {
    const wrapper = mount(DsTextInput, {
      props: {
        label: 'Identifier',
        modelValue: '',
        hint: 'Lowercase only',
        error: 'Required',
        required: true,
      },
    })
    const input = wrapper.find('input')
    const label = wrapper.find('label')
    expect(label.attributes('for')).toBe(input.attributes('id'))
    expect(input.attributes('aria-describedby')).toContain('hint')
    expect(input.attributes('aria-describedby')).toContain('error')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(input.attributes('aria-required')).toBe('true')
    expect(wrapper.find('[role="alert"]').text()).toContain('Required')
  })

  it('toggles a checkbox with its native control and exposes mixed state', async () => {
    const wrapper = mount(DsCheckbox, { props: { label: 'Enabled', modelValue: false } })
    const input = wrapper.find('input[type="checkbox"]')
    await input.setValue(true)
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([true])

    await wrapper.setProps({ indeterminate: true })
    expect(input.attributes('aria-checked')).toBe('mixed')
    expect((input.element as HTMLInputElement).indeterminate).toBe(true)
  })

  it('never emits when a checkbox is read-only', async () => {
    const wrapper = mount(DsCheckbox, {
      props: { label: 'Enabled', modelValue: false, readonly: true },
    })
    await wrapper.find('input').setValue(true)
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })

  it('implements the toggle as a labelled switch', async () => {
    const wrapper = mount(DsToggle, {
      props: { label: 'Auto-scroll', modelValue: false, description: 'Pause while reading' },
    })
    const button = wrapper.find('[role="switch"]')
    expect(button.attributes('aria-checked')).toBe('false')
    expect(button.attributes('aria-labelledby')).toBeTruthy()
    expect(button.attributes('aria-describedby')).toBeTruthy()
    await button.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([true])

    await wrapper.setProps({ readonly: true })
    await button.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
  })

  it('moves and selects radios with arrows, Home and End', async () => {
    const wrapper = mount(DsRadioGroup, {
      attachTo: document.body,
      props: {
        legend: 'Schedule',
        modelValue: 'daily',
        options: [
          { value: 'daily', label: 'Daily' },
          { value: 'weekly', label: 'Weekly' },
          { value: 'manual', label: 'Manual' },
        ],
      },
    })
    const inputs = wrapper.findAll('input[type="radio"]')
    await inputs[0]?.trigger('keydown', { key: 'ArrowDown' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['weekly'])
    await nextTick()
    expect(document.activeElement).toBe(inputs[1]?.element)

    await inputs[1]?.trigger('keydown', { key: 'End' })
    expect(wrapper.emitted('update:modelValue')?.[1]).toEqual(['manual'])
    await inputs[2]?.trigger('keydown', { key: 'Home' })
    expect(wrapper.emitted('update:modelValue')?.[2]).toEqual(['daily'])
  })

  it('moves the slider with arrows, Page and Home/End', async () => {
    const wrapper = mount(DsSlider, {
      props: { label: 'Threshold', modelValue: 40, min: 0, max: 100, step: 5 },
    })
    const input = wrapper.find('input[type="range"]')
    await input.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([45])
    await input.trigger('keydown', { key: 'PageDown' })
    const last = wrapper.emitted('update:modelValue')?.at(-1)?.[0]
    expect(last).toBe(0)
    await input.trigger('keydown', { key: 'End' })
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toBe(100)
    expect(wrapper.find('[data-testid="slider-value"]').text()).toBeTruthy()
  })

  it('opens the select, navigates options and cancels with Escape without emitting', async () => {
    const wrapper = mount(DsSelect, {
      attachTo: document.body,
      props: { label: 'State', modelValue: 'alpha', options },
    })
    const trigger = wrapper.find('[role="combobox"]')
    expect(trigger.attributes('aria-expanded')).toBe('false')
    await trigger.trigger('keydown', { key: 'ArrowDown' })
    expect(trigger.attributes('aria-expanded')).toBe('true')
    const panel = wrapper.find('[role="listbox"]')
    expect(panel.exists()).toBe(true)

    await panel.trigger('keydown', { key: 'ArrowDown' })
    await panel.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['beta'])

    await trigger.trigger('keydown', { key: 'ArrowDown' })
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
  })

  it('adds an in-panel search above ten options', async () => {
    const many = Array.from({ length: 12 }, (_, index) => ({
      value: `option-${index}`,
      label: `Option ${index}`,
    }))
    const wrapper = mount(DsSelect, {
      attachTo: document.body,
      props: { label: 'State', modelValue: 'option-0', options: many },
    })
    await wrapper.find('[role="combobox"]').trigger('keydown', { key: 'ArrowDown' })
    await nextTick()
    const search = wrapper.find('input[type="search"]')
    expect(search.exists()).toBe(true)
    expect(document.activeElement).toBe(search.element)
  })

  it('keeps the multi-select open while toggling and removes the last tag with Backspace', async () => {
    const wrapper = mount(DsMultiSelect, {
      attachTo: document.body,
      props: { label: 'Plugins', modelValue: ['alpha'], options },
    })
    const trigger = wrapper.find('[role="combobox"]')
    expect(trigger.attributes('aria-label')).toContain('1 selected')
    await trigger.trigger('keydown', { key: 'ArrowDown' })
    const panel = wrapper.find('[role="listbox"]')
    expect(panel.attributes('aria-multiselectable')).toBe('true')
    await panel.trigger('keydown', { key: ' ' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([[]])
    expect(wrapper.find('[role="listbox"]').exists()).toBe(true)

    await trigger.trigger('keydown', { key: 'Backspace' })
    expect(wrapper.emitted('update:modelValue')?.[1]).toEqual([[]])
    expect(wrapper.find('[aria-label="Remove Alpha"]').exists()).toBe(true)
  })

  it('debounces search events by 300 ms and clears with Escape', async () => {
    vi.useFakeTimers()
    const wrapper = mount(DsSearchInput, {
      props: { label: 'Search', modelValue: '', resultCount: null },
    })
    const input = wrapper.find('input[type="search"]')
    await input.setValue('orb')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['orb'])
    expect(wrapper.emitted('search')).toBeUndefined()

    vi.advanceTimersByTime(299)
    await nextTick()
    expect(wrapper.emitted('search')).toBeUndefined()
    vi.advanceTimersByTime(1)
    expect(wrapper.emitted('search')?.[0]).toEqual(['orb'])

    await wrapper.setProps({ resultCount: 3 })
    expect(wrapper.find('[role="status"]').text()).toBe('3 results')
    await input.trigger('keydown', { key: 'Escape' })
    expect(wrapper.emitted('search')?.at(-1)).toEqual([''])
  })

  it('exposes a calendar dialog: arrows move the day, Enter selects and Escape closes', async () => {
    const wrapper = mount(DsDatePicker, {
      attachTo: document.body,
      props: { label: 'Run date', modelValue: '2026-11-15' },
    })
    const input = wrapper.find('input')
    await input.trigger('click')
    const dialog = wrapper.find('[role="dialog"]')
    expect(dialog.exists()).toBe(true)
    expect(input.attributes('aria-expanded')).toBe('true')

    await dialog.trigger('keydown', { key: 'ArrowRight' })
    await dialog.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['2026-11-16'])
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)

    await input.trigger('click')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await nextTick()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(document.activeElement).toBe(input.element)
  })
})
