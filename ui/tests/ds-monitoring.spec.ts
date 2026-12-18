import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsConnectionStatus from '@/components/ds/monitoring/DsConnectionStatus.vue'
import DsEventStream from '@/components/ds/monitoring/DsEventStream.vue'
import DsLiveActivity from '@/components/ds/monitoring/DsLiveActivity.vue'
import type { StreamEvent } from '@/components/ds/types'

afterEach(() => {
  vi.useRealTimers()
})

function stream(count: number, offset = 0): StreamEvent[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `event-${offset + index}`,
    type: index % 2 === 0 ? 'task.started' : 'task.completed',
    message: `Event ${offset + index}`,
    time: new Date(Date.now() - (count - index) * 1000).toISOString(),
  }))
}

describe('connection status (CONN-001/002)', () => {
  it('names every connection state with a glyph and a live region', () => {
    const connected = mount(DsConnectionStatus, { props: { status: 'connected' } })
    expect(connected.text()).toContain('Connected')
    expect(connected.find('[role="status"]').attributes('aria-live')).toBe('polite')
    expect(connected.find('.ds-alert').exists()).toBe(false)

    const reconnecting = mount(DsConnectionStatus, {
      props: { status: 'reconnecting', attempts: { current: 3, max: 10 } },
    })
    expect(reconnecting.text()).toContain('Reconnecting')
    expect(reconnecting.text()).toContain('attempt 3/10')
  })

  it('keeps the status visible and announces staleness when disconnected', () => {
    const wrapper = mount(DsConnectionStatus, {
      props: {
        status: 'disconnected',
        lastDataAt: new Date(Date.now() - 120_000).toISOString(),
      },
    })
    expect(wrapper.find('[role="status"]').text()).toContain('Disconnected')
    const alert = wrapper.find('.ds-alert')
    expect(alert.exists()).toBe(true)
    expect(alert.text()).toContain('Disconnected')
    expect(alert.text()).toContain('Last data')
  })
})

describe('live activity indicator (LIVE-001/002)', () => {
  it('labels live, paused and idle states in text, not only through the dot', async () => {
    const live = mount(DsLiveActivity, { props: { active: true } })
    expect(live.text()).toBe('Live')
    expect(live.attributes('data-state')).toBe('running')
    expect(live.attributes('aria-pressed')).toBe('false')
    await live.trigger('click')
    expect(live.emitted('toggle')).toHaveLength(1)

    const paused = mount(DsLiveActivity, { props: { active: true, paused: true } })
    expect(paused.text()).toBe('Paused')
    expect(paused.attributes('aria-pressed')).toBe('true')

    const idle = mount(DsLiveActivity, { props: { active: false } })
    expect(idle.text()).toBe('Idle')
  })
})

describe('event stream (STREAM-001/002)', () => {
  it('batches incoming events every 100 ms', async () => {
    vi.useFakeTimers()
    const wrapper = mount(DsEventStream, { props: { events: stream(2) } })
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(2)

    await wrapper.setProps({ events: stream(5) })
    vi.advanceTimersByTime(99)
    await nextTick()
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(2)

    vi.advanceTimersByTime(1)
    await nextTick()
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(5)
  })

  it('queues events while paused and flushes on resume', async () => {
    vi.useFakeTimers()
    const wrapper = mount(DsEventStream, { props: { events: stream(2) } })
    await wrapper.find('.ds-live').trigger('click')

    await wrapper.setProps({ events: stream(4) })
    vi.advanceTimersByTime(200)
    await nextTick()
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(2)
    expect(wrapper.text()).toContain('2 queued')

    await wrapper.find('.ds-live').trigger('click')
    await nextTick()
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(4)
  })

  it('announces a disconnected source without hiding received events', () => {
    const wrapper = mount(DsEventStream, {
      props: {
        events: stream(3),
        connection: 'disconnected',
        lastDataAt: new Date(Date.now() - 60_000).toISOString(),
      },
    })
    expect(wrapper.find('.ds-alert').exists()).toBe(true)
    expect(wrapper.findAll('.ds-event-stream__item')).toHaveLength(3)
  })
})
