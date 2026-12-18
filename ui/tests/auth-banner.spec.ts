import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CoreAuthBanner from '@/components/CoreAuthBanner.vue'
import { resetCoreRuntime } from '@/services/api-base'
import {
  authRequired,
  markAuthRejected,
  resetAuthToken,
  setAuthToken,
} from '@/services/auth-token'
import { fetchHealth } from '@/services/health'

const navigate = vi.fn()

vi.mock('@/stores/router', () => ({
  useRouterStore: () => ({ navigate }),
}))

describe('authentication banner (API-AUTH-001)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetCoreRuntime()
    resetAuthToken()
    navigate.mockReset()
  })

  afterEach(() => {
    window.localStorage.clear()
    resetCoreRuntime()
    resetAuthToken()
  })

  it('stays hidden until a 401 is observed', () => {
    const wrapper = mount(CoreAuthBanner)
    expect(wrapper.find('[data-testid="core-auth-banner"]').exists()).toBe(false)
  })

  it('explains a missing token and links to Settings > Connection', async () => {
    markAuthRejected()
    const wrapper = mount(CoreAuthBanner)

    expect(wrapper.text()).toContain('Core authentication required')
    expect(wrapper.text()).toContain('Paste the loopback token')
    await wrapper.find('button').trigger('click')
    expect(navigate).toHaveBeenCalledWith('/settings/connection')
  })

  it('explains a rejected token when one is configured', () => {
    setAuthToken('wrong-token')
    markAuthRejected()
    const wrapper = mount(CoreAuthBanner)
    expect(wrapper.text()).toContain('The Core refused the current token')
  })

  it('marks the token rejected when the health route answers 401', async () => {
    const impl = (async () =>
      new Response(JSON.stringify({ error: { code: 'UNAUTHENTICATED', message: 'no' } }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      })) as unknown as typeof fetch
    expect(authRequired.value).toBe(false)
    await fetchHealth(impl)
    await flushPromises()
    expect(authRequired.value).toBe(true)
  })
})
