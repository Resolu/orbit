import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import DsMetricCard from '@/components/ds/cards/DsMetricCard.vue'
import DsAvatar from '@/components/ds/data/DsAvatar.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsProgress from '@/components/ds/data/DsProgress.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTimeline from '@/components/ds/data/DsTimeline.vue'
import { FUNCTIONAL_STATES } from '@/components/ds/types'
import { stateLabel } from '@/components/ds/status'

describe('status indicator (COLOR-STATE-003, STATUS-002)', () => {
  it('covers the nine canonical states with a glyph, a label and a state attribute', () => {
    for (const state of FUNCTIONAL_STATES) {
      const wrapper = mount(DsStatusIndicator, { props: { state, object: 'Task #12' } })
      expect(wrapper.attributes('data-state')).toBe(state)
      expect(wrapper.attributes('aria-label')).toBe(`Task #12: ${stateLabel(state)}`)
      expect(wrapper.find('.ds-status__glyph').exists()).toBe(true)
      expect(wrapper.find('.ds-status__label').text()).toBe(stateLabel(state))
    }
  })

  it('never keeps the label only in colour and names the unknown state explicitly', () => {
    const wrapper = mount(DsStatusIndicator, { props: { state: 'unknown', compact: true } })
    expect(wrapper.text()).toContain('Unknown')
    expect(wrapper.find('.ds-visually-hidden').text()).toBe('Unknown')
    expect(wrapper.attributes('aria-label')).toBe('Unknown')
    expect(wrapper.find('.ds-status__glyph').exists()).toBe(true)
  })
})

describe('metric card (METRIC-004)', () => {
  it('renders an em dash and hides the unit when the value is missing', () => {
    const wrapper = mount(DsMetricCard, { props: { label: 'Latency', value: null, unit: 'ms' } })
    expect(wrapper.find('.ds-metric__value').text()).toBe('—')
    expect(wrapper.attributes('data-missing')).toBe('true')
    expect(wrapper.find('.ds-metric__unit').exists()).toBe(false)
    expect(wrapper.find('.ds-metric__missing-icon').attributes('title')).toBe('Unavailable')
  })

  it('treats zero as a real value, not a missing one', () => {
    const wrapper = mount(DsMetricCard, { props: { label: 'Queue depth', value: 0 } })
    expect(wrapper.find('.ds-metric__value').text()).toBe('0')
    expect(wrapper.attributes('data-missing')).toBe('false')
  })
})

describe('data display', () => {
  it('truncates long badges visually while keeping the full label in the title', () => {
    const label = 'a-very-long-badge-label-that-cannot-fit'
    const wrapper = mount(DsBadge, { props: { label } })
    expect(wrapper.text()).toBe('a-very-long-badge-l…')
    expect(wrapper.attributes('title')).toBe(label)
  })

  it('falls back to initials and exposes the status in the avatar name', () => {
    const wrapper = mount(DsAvatar, {
      props: { name: 'Ada Lovelace', size: 32, status: 'Running' },
    })
    expect(wrapper.text()).toBe('AL')
    expect(wrapper.attributes('role')).toBe('img')
    expect(wrapper.attributes('aria-label')).toBe('Ada Lovelace status: Running')
    expect(wrapper.classes()).toContain('ds-avatar--32')
  })

  it('marks indeterminate progress busy and clamps values', () => {
    const indeterminate = mount(DsProgress, { props: { value: null } })
    const bar = indeterminate.find('[role="progressbar"]')
    expect(bar.attributes('aria-busy')).toBe('true')
    expect(bar.attributes('aria-valuenow')).toBeUndefined()
    expect(indeterminate.find('.ds-progress').classes()).toContain('ds-progress--indeterminate')

    const clamped = mount(DsProgress, { props: { value: 150, max: 100 } })
    expect(clamped.find('.ds-progress__fill').attributes('style')).toContain('width: 100%')

    const failed = mount(DsProgress, { props: { value: 40, failed: true } })
    expect(failed.text()).toContain('Failed')
  })

  it('keeps skeletons decorative and the loading region announced', () => {
    const skeleton = mount(DsSkeleton, { props: { variant: 'text' } })
    expect(skeleton.find('.ds-skeleton').attributes('aria-hidden')).toBe('true')

    const empty = mount(DsEmptyState, {
      props: { title: 'No results', description: 'Reset filters.', actionLabel: 'Reset' },
    })
    expect(empty.attributes('aria-live')).toBe('polite')
    expect(empty.findAll('button')).toHaveLength(1)
    expect(empty.findAll('button')[0]?.text()).toBe('Reset')
  })

  it('renders one timeline node per canonical state', () => {
    const items = FUNCTIONAL_STATES.map((state) => ({
      id: state,
      label: stateLabel(state),
      state,
      time: '2026-11-30T10:00:00.000Z',
    }))
    const wrapper = mount(DsTimeline, { props: { items } })
    const nodes = wrapper.findAll('.ds-timeline__item')
    expect(nodes).toHaveLength(9)
    nodes.forEach((node, index) => {
      expect(node.find('.ds-timeline__node-glyph').exists()).toBe(true)
      expect(node.text()).toContain(stateLabel(FUNCTIONAL_STATES[index]!))
    })
  })

  it('copies the code block content and announces the language', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })
    const wrapper = mount(DsCodeBlock, { props: { code: '{"a":1}', language: 'json' } })
    expect(wrapper.text()).toContain('Language: json')
    expect(wrapper.find('.ds-code__copy').attributes('aria-label')).toBe('Copy code')
    await wrapper.find('.ds-code__copy').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('{"a":1}')
  })
})
