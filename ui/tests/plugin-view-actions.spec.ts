/**
 * Prompt 15-06 §5.4 — view actions consumed by the UI Host.
 *
 * Covered: the invoke answer is used (payload binding), a failed answer is
 * mapped to a localized toast, the targeted GET refresh keeps the payload,
 * and a second click while the invocation is in flight is ignored (loading
 * state, no double call).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import { useToastStore } from '@/stores/toasts'
import {
  CATALOG_FIXTURE,
  INVOCATION_ID,
  descriptorFixture,
  fakeApi,
  viewFixture,
} from './plugin-view-fixtures'

import type { FakeDescriptorApi } from './plugin-view-fixtures'

async function mountHost(api: FakeDescriptorApi) {
  const wrapper = mount(PluginViewHost, {
    props: { view: viewFixture(), api: api as unknown as never },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

function shadowOf(wrapper: ReturnType<typeof mount>): ShadowRoot {
  const host = wrapper.find('.plugin-view-host__shadow').element as HTMLElement
  if (host.shadowRoot === null) throw new Error('no shadow root')
  return host.shadowRoot
}

function findButton(shadow: ShadowRoot, label: string): HTMLButtonElement {
  const button = Array.from(shadow.querySelectorAll('button')).find((candidate) =>
    candidate.textContent?.includes(label),
  )
  if (button === undefined) throw new Error(`no button labelled ${label}`)
  return button
}

beforeEach(() => {
  setActivePinia(createPinia())
  document.body.innerHTML = ''
})

describe('plugin view actions (15-06 §5.4)', () => {
  it('stores the invoke payload and keeps it across the targeted GET refresh', async () => {
    const descriptor = descriptorFixture()
    const root = descriptor['root'] as Record<string, unknown>
    const children = root['children'] as Array<Record<string, unknown>>
    children.push({
      id: 'payload-text',
      type: 'Text',
      variant: 'body-md',
      text: {
        source: 'payload',
        path: `${INVOCATION_ID}.message`,
        invocation_id: INVOCATION_ID,
      },
    })
    const api = fakeApi({ descriptor, invokePayload: { message: 'Computed by the plugin' } })
    const wrapper = await mountHost(api)
    findButton(shadowOf(wrapper), 'Refresh').click()
    await flushPromises()
    expect(api.invoke).toHaveBeenCalledTimes(1)
    expect(shadowOf(wrapper).textContent).toContain('Computed by the plugin')
    wrapper.unmount()
  })

  it('maps a failed invocation answer to the localized failure toast', async () => {
    const toasts = useToastStore()
    const api = fakeApi()
    api.invoke.mockResolvedValue({
      invocation_id: INVOCATION_ID,
      status: 'failed',
      error: { code: 'PLUGIN_ERROR', message: 'The plugin action failed.', request_id: 'req_x' },
    })
    const wrapper = await mountHost(api)
    findButton(shadowOf(wrapper), 'Refresh').click()
    await flushPromises()
    expect(toasts.toasts.some((toast) => toast.message === CATALOG_FIXTURE['error.refresh'])).toBe(
      true,
    )
    wrapper.unmount()
  })

  it('ignores a second click while the invocation is in flight', async () => {
    let release: (value: unknown) => void = () => {}
    const pending = new Promise((resolve) => {
      release = resolve
    })
    const api = fakeApi()
    api.invoke.mockImplementation(() => pending)
    const wrapper = await mountHost(api)
    const button = findButton(shadowOf(wrapper), 'Refresh')
    button.click()
    await flushPromises()
    const loadingButton = findButton(shadowOf(wrapper), 'Refresh')
    expect(loadingButton.disabled).toBe(true)
    loadingButton.click()
    await flushPromises()
    expect(api.invoke).toHaveBeenCalledTimes(1)
    release({ invocation_id: INVOCATION_ID, status: 'completed' })
    await flushPromises()
    expect(findButton(shadowOf(wrapper), 'Refresh').disabled).toBe(false)
    wrapper.unmount()
  })
})
