import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsLogViewer from '@/components/ds/data/DsLogViewer.vue'
import type { LogLine } from '@/components/ds/types'

afterEach(() => {
  vi.useRealTimers()
})

function lines(count: number): LogLine[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `line-${index}`,
    time: new Date(Date.UTC(2026, 10, 30, 10, 0, index)).toISOString(),
    level: index % 2 === 0 ? 'info' : 'error',
    message: index === 3 ? 'Request timed out after 300 ms' : `Core event #${index} processed`,
  }))
}

describe('log viewer (LOG-001..005)', () => {
  it('bounds the buffer to maxLines and reports trimmed lines', () => {
    const wrapper = mount(DsLogViewer, { props: { lines: lines(12), maxLines: 5 } })
    expect(wrapper.findAll('.ds-log__line')).toHaveLength(5)
    expect(wrapper.find('.ds-log__footer').text()).toContain('7 older lines trimmed')
  })

  it('filters by level through the custom select', async () => {
    const wrapper = mount(DsLogViewer, { props: { lines: lines(6) } })
    expect(wrapper.findAll('.ds-log__line')).toHaveLength(6)

    await wrapper.find('.ds-log__toolbar .ds-select__trigger').trigger('click')
    const option = wrapper
      .findAll('[role="option"]')
      .find((entry) => entry.text().toUpperCase() === 'ERROR')
    expect(option).toBeTruthy()
    await option?.trigger('click')
    await nextTick()

    const visible = wrapper.findAll('.ds-log__line')
    expect(visible).toHaveLength(3)
    visible.forEach((line) => expect(line.attributes('data-level')).toBe('error'))
  })

  it('debounces search, highlights matches and keeps a bounded result set', async () => {
    vi.useFakeTimers()
    const wrapper = mount(DsLogViewer, { props: { lines: lines(8) } })
    const search = wrapper.find('input[type="search"]')
    await search.setValue('timed out')
    expect(wrapper.findAll('.ds-log__line')).toHaveLength(8)

    vi.advanceTimersByTime(299)
    await nextTick()
    expect(wrapper.findAll('.ds-log__line')).toHaveLength(8)
    vi.advanceTimersByTime(1)
    await nextTick()

    const visible = wrapper.findAll('.ds-log__line')
    expect(visible).toHaveLength(1)
    expect(visible[0]?.find('mark').text()).toBe('timed out')
    expect(wrapper.find('.ds-log__footer').text()).toContain('1 matches')
  })

  it('suspends auto-scroll while reading and offers a new-lines button', async () => {
    const wrapper = mount(DsLogViewer, {
      attachTo: document.body,
      props: { lines: lines(4) },
    })
    const viewport = wrapper.find('.ds-log__viewport').element as HTMLElement
    Object.defineProperty(viewport, 'scrollHeight', { configurable: true, value: 1000 })
    Object.defineProperty(viewport, 'clientHeight', { configurable: true, value: 300 })

    viewport.scrollTop = 0
    await wrapper.find('.ds-log__viewport').trigger('scroll')
    expect(wrapper.find('.ds-log__return').exists()).toBe(false)

    await wrapper.setProps({ lines: lines(5) })
    const returnButton = wrapper.find('.ds-log__return')
    expect(returnButton.exists()).toBe(true)
    expect(returnButton.text()).toContain('1 new lines')

    await returnButton.trigger('click')
    await nextTick()
    expect(wrapper.find('.ds-log__return').exists()).toBe(false)
    expect(viewport.scrollTop).toBe(1000)
  })
})
