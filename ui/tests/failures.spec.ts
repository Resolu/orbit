import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import { failingFetch, jsonFetch } from './helpers'

describe('failure paths (ERR-004, CUI-202, TOKEN-003)', () => {
  it('shows the offline banner, disables remote actions and keeps cached content readable', async () => {
    const wrapper = mount(AppShell, {
      props: { fetchImpl: failingFetch() },
      slots: { content: '<p data-test="cached">Cached plugin list</p>' },
    })
    await flushPromises()

    const shell = wrapper.find('.orbit-shell')
    expect(shell.attributes('data-shell-state')).toBe('offline')
    expect(shell.attributes('data-banner')).toBe('offline')
    expect(wrapper.find('[data-status]').attributes('data-status')).toBe('offline')
    expect(wrapper.findAll('.transverse-banner')).toHaveLength(1)
    const banner = wrapper.find('.transverse-banner--offline')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('Offline — showing cached data')
    const remoteAction = banner.find('button')
    expect(remoteAction.attributes('disabled')).toBeDefined()
    expect(remoteAction.attributes('title')).toBe('Reconnect to use remote actions')
    expect(wrapper.find('[data-test="cached"]').text()).toBe('Cached plugin list')
    expect(wrapper.find('[data-state="offline"]').exists()).toBe(true)
  })

  it('keeps unknown status on invalid health data and offers a recovery action', async () => {
    const wrapper = mount(AppShell, {
      props: {
        fetchImpl: jsonFetch({ status: 'not-a-state', components: 'not-an-array' }),
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-status]').attributes('data-status')).toBe('unknown')
    expect(wrapper.find('[data-status]').text()).toContain('Unknown')
    expect(wrapper.find('.orbit-shell').attributes('data-shell-state')).toBe('error')
    const alert = wrapper.find('[role="alert"]')
    expect(alert.exists()).toBe(true)
    expect(alert.text()).toContain('Unable to reach the Orbit Core')
    expect(alert.find('button').text()).toContain('Retry')
  })

  it('does not crash on a malformed health payload', async () => {
    const brokenJson = (async () => ({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError('Unexpected token')
      },
    })) as unknown as typeof fetch
    const wrapper = mount(AppShell, { props: { fetchImpl: brokenJson } })
    await flushPromises()
    expect(wrapper.find('[data-status]').attributes('data-status')).toBe('unknown')
    expect(wrapper.find('.orbit-shell').exists()).toBe(true)
  })
})
