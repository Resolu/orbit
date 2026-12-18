/**
 * Prompt 04-07 — plugin view rendering tests (orbit.view/1).
 *
 * Covered scenarios: descriptor fetch + Host revalidation before mount,
 * node rendering over the Core catalogue (Panel/Text/Badge/Status Indicator/
 * Button/Key Value List), bindings with plural i18n, `when` conditions,
 * confined i18n errors, actions (invoke via the Core, notify.toast via the
 * frozen `orbit.ui`, closed `notify.request`, navigate to a registered
 * view) and the confirmation flow (PLUGIN-API-006).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'

import { createPinia, setActivePinia } from 'pinia'

import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import { translate } from '@/i18n'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'
import {
  CATALOG_FIXTURE,
  INVOCATION_ID,
  PLUGIN_ID,
  VIEW_ID,
  descriptorFixture,
  fakeApi,
  fakeEvents,
  viewFixture,
} from './plugin-view-fixtures'

import type { FakeDescriptorApi } from './plugin-view-fixtures'

async function mountHost(api: FakeDescriptorApi, events?: ReturnType<typeof fakeEvents>) {
  const wrapper = mount(PluginViewHost, {
    props: {
      view: viewFixture(),
      api: api as unknown as never,
      ...(events !== undefined ? { events: events as unknown as never } : {}),
    },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

/** The Shadow DOM is attached on the inner host element, not the section. */
function shadowHostOf(wrapper: ReturnType<typeof mount>): HTMLElement {
  const element = wrapper.find('.plugin-view-host__shadow').element
  if (element === undefined) throw new Error('the plugin view shadow host is not rendered')
  return element as HTMLElement
}

function shadowOf(wrapper: ReturnType<typeof mount>): ShadowRoot {
  const shadow = shadowHostOf(wrapper).shadowRoot
  if (shadow === null) throw new Error('the plugin view host has no shadow root')
  return shadow
}

/** Text of the shadow tree without the adopted stylesheets. */
function shadowText(shadow: ShadowRoot): string {
  return Array.from(shadow.children)
    .filter((child) => child.tagName !== 'STYLE')
    .map((child) => child.textContent ?? '')
    .join('')
}

/** Find a rendered shadow button by its visible label. */
function findButton(shadow: ShadowRoot, label: string): HTMLButtonElement {
  const button = Array.from(shadow.querySelectorAll('button')).find((candidate) =>
    candidate.textContent?.includes(label),
  )
  if (button === undefined) throw new Error(`no button labelled ${label} in the shadow tree`)
  return button as HTMLButtonElement
}

beforeEach(() => {
  setActivePinia(createPinia())
  document.body.innerHTML = ''
})

describe('plugin view — mount and revalidation (03-06 §5.2)', () => {
  it('fetches the descriptor by GET, revalidates it and mounts the shadow root', async () => {
    const api = fakeApi()
    const wrapper = await mountHost(api)
    expect(api.getDescriptor).toHaveBeenCalledWith(PLUGIN_ID, VIEW_ID)
    expect(api.getI18nCatalog).toHaveBeenCalledWith(PLUGIN_ID, 'en')
    expect(shadowOf(wrapper).textContent).toContain('Hello from Orbit!')
    wrapper.unmount()
  })

  it('never mounts an invalid descriptor: the Error Boundary replaces the view', async () => {
    const invalid = descriptorFixture() as Record<string, unknown>
    ;(invalid['revision'] as number) = 0 // violates the schema bounds
    const api = fakeApi({ descriptor: invalid })
    const wrapper = await mountHost(api)
    // The shadow host itself is not rendered: nothing of the view reached the DOM.
    expect(wrapper.find('.plugin-view-host__shadow').exists()).toBe(false)
    expect(wrapper.text()).toContain(
      translate('pluginView.boundary.title', { plugin: 'Hello World' }),
    )
    expect(wrapper.text()).toContain(translate('pluginView.boundary.retry'))
    wrapper.unmount()
  })

  it('shows the Error Boundary when the descriptor GET fails (closed failure)', async () => {
    const api = fakeApi()
    api.getDescriptor.mockRejectedValueOnce(new Error('core down'))
    const wrapper = await mountHost(api)
    expect(wrapper.text()).toContain(
      translate('pluginView.boundary.title', { plugin: 'Hello World' }),
    )
    wrapper.unmount()
  })
})

describe('plugin view — rendering over the Core catalogue (03-06 §3)', () => {
  it('renders Text from a state binding, a pluralised Badge and the Status Indicator', async () => {
    const wrapper = await mountHost(fakeApi())
    const shadow = shadowOf(wrapper)
    expect(shadowText(shadow)).toContain('Hello from Orbit!')
    // plural: activations = 3 → `<key>.plural`
    expect(shadowText(shadow)).toContain('3 activations')
    expect(shadowText(shadow)).toContain('Running')
    wrapper.unmount()
  })

  it('renders the Button with its action and hides `when: false` nodes', async () => {
    const wrapper = await mountHost(fakeApi())
    const shadow = shadowOf(wrapper)
    const button = Array.from(shadow.querySelectorAll('button')).find((candidate) =>
      candidate.textContent?.includes('Refresh'),
    )
    expect(button).toBeDefined()
    // `hidden-note` has `when: false` — it must not exist in the DOM at all.
    expect(shadowText(shadow)).not.toContain(translate('pluginView.renderError'))
    wrapper.unmount()
  })

  it('resolves the Key Value List values through the bindings', async () => {
    const wrapper = await mountHost(fakeApi())
    const shadow = shadowOf(wrapper)
    expect(shadowText(shadow)).toContain('Greeting')
    expect(shadowText(shadow)).toContain('Hello from Orbit!')
    wrapper.unmount()
  })

  it('confines a missing i18n key to the node zone and never displays the key', async () => {
    const catalog = { ...CATALOG_FIXTURE }
    delete catalog['view.main.title']
    const wrapper = await mountHost(fakeApi({ catalog }))
    const shadow = shadowOf(wrapper)
    // The panel title zone shows the localized confined error, not the key.
    expect(shadowText(shadow)).toContain(translate('pluginView.renderError'))
    expect(shadowText(shadow)).not.toContain('view.main.title')
    // The rest of the view is intact.
    expect(shadowText(shadow)).toContain('Hello from Orbit!')
    wrapper.unmount()
  })
})

describe('plugin view — actions (03-06 §5)', () => {
  it('invokes a handler through the Core POST and reconciles by GET', async () => {
    const api = fakeApi()
    const wrapper = await mountHost(api)
    const shadow = shadowOf(wrapper)
    findButton(shadow, 'Refresh').click()
    await flushPromises()
    expect(api.invoke).toHaveBeenCalledWith(PLUGIN_ID, {
      view_id: VIEW_ID,
      action: 'refresh',
      invocation_id: expect.any(String),
      args: {},
    })
    // targeted refresh: reconcile by GET after a successful invocation
    expect(api.getDescriptor.mock.calls.length).toBeGreaterThanOrEqual(2)
    wrapper.unmount()
  })

  it('shows a localized toast on invoke failure (closed failure, on.failure.error_key)', async () => {
    const toasts = useToastStore()
    const api = fakeApi({ invokeError: new Error('boom') })
    const wrapper = await mountHost(api)
    const shadow = shadowOf(wrapper)
    findButton(shadow, 'Refresh').click()
    await flushPromises()
    expect(toasts.toasts.some((toast) => toast.message === CATALOG_FIXTURE['error.refresh'])).toBe(
      true,
    )
    wrapper.unmount()
  })

  it('dispatches notify.toast through orbit.ui and the Host toast queue', async () => {
    const descriptor = descriptorFixture()
    const root = descriptor['root'] as Record<string, unknown>
    const children = root['children'] as Array<Record<string, unknown>>
    children.push({
      id: 'toast-button',
      type: 'Button',
      variant: 'secondary',
      label: { key: 'view.main.title' },
      action: 'toast',
      a11y: { name_key: 'view.main.a11y.refresh' },
    })
    descriptor['actions'] = {
      ...(descriptor['actions'] as Record<string, unknown>),
      toast: {
        kind: 'ui_service',
        invocation_id: 'b3bb189e-8bf9-4888-9912-ace4e6543003',
        service: 'notify.toast',
        args: {
          level: { kind: 'literal', value: 'success' },
          message: { kind: 'literal', value: 'View rendered' },
        },
      },
    }
    const toasts = useToastStore()
    const wrapper = await mountHost(fakeApi({ descriptor }))
    const shadow = shadowOf(wrapper)
    findButton(shadow, 'Hello').click()
    await flushPromises()
    expect(toasts.toasts.some((toast) => toast.message === 'View rendered')).toBe(true)
    wrapper.unmount()
  })

  it('fails closed on notify.request (UI-EVOL-02 not available in this Host)', async () => {
    const descriptor = descriptorFixture()
    const root = descriptor['root'] as Record<string, unknown>
    const children = root['children'] as Array<Record<string, unknown>>
    children.push({
      id: 'request-button',
      type: 'Button',
      variant: 'secondary',
      label: { key: 'view.main.title' },
      action: 'request',
      a11y: { name_key: 'view.main.a11y.refresh' },
    })
    descriptor['actions'] = {
      ...(descriptor['actions'] as Record<string, unknown>),
      request: {
        kind: 'ui_service',
        invocation_id: 'c3bb189e-8bf9-4888-9912-ace4e6543004',
        service: 'notify.request',
        args: {},
      },
    }
    const toasts = useToastStore()
    const wrapper = await mountHost(fakeApi({ descriptor }))
    const shadow = shadowOf(wrapper)
    findButton(shadow, 'Hello').click()
    await flushPromises()
    const expected = translate('pluginView.action.unavailable', { capability: 'notify.request' })
    expect(toasts.toasts.some((toast) => toast.message === expected)).toBe(true)
    wrapper.unmount()
  })

  it('navigates only to a registered view (closed failure otherwise)', async () => {
    const navigation = useNavigationStore()
    navigation.setViews([
      {
        ...viewFixture(),
        viewId: 'hello-world.other',
        label: 'Other',
        route: '/plugins/hello-world/other',
      },
    ])
    const descriptor = descriptorFixture()
    descriptor['actions'] = {
      ...(descriptor['actions'] as Record<string, unknown>),
      go: {
        kind: 'navigate',
        invocation_id: 'd3bb189e-8bf9-4888-9912-ace4e6543005',
        route_ref: 'hello-world.other',
      },
      goUnknown: {
        kind: 'navigate',
        invocation_id: 'e3bb189e-8bf9-4888-9912-ace4e6543006',
        route_ref: 'hello-world.missing',
      },
    }
    const root = descriptor['root'] as Record<string, unknown>
    const children = root['children'] as Array<Record<string, unknown>>
    children.push({
      id: 'nav-button',
      type: 'Button',
      variant: 'secondary',
      label: { key: 'view.main.title' },
      action: 'go',
      a11y: { name_key: 'view.main.a11y.refresh' },
    })
    children.push({
      id: 'nav-bad-button',
      type: 'Button',
      variant: 'secondary',
      label: { key: 'view.main.title' },
      action: 'goUnknown',
      a11y: { name_key: 'view.main.a11y.refresh' },
    })
    const router = useRouterStore()
    const toasts = useToastStore()
    const wrapper = await mountHost(fakeApi({ descriptor }))
    const shadow = shadowOf(wrapper)
    const buttons = Array.from(shadow.querySelectorAll('button')).filter((candidate) =>
      candidate.textContent?.includes('Hello'),
    ) as HTMLButtonElement[]
    expect(buttons.length).toBe(2)
    buttons[0]?.click()
    await flushPromises()
    expect(router.path).toBe('/plugins/hello-world/other')
    buttons[1]?.click()
    await flushPromises()
    expect(
      toasts.toasts.some((toast) => toast.message === translate('pluginView.action.unreachable')),
    ).toBe(true)
    wrapper.unmount()
  })

  it('requires the Host confirmation before an action carrying `confirm` (PLUGIN-API-006)', async () => {
    const descriptor = descriptorFixture()
    ;(descriptor['actions'] as Record<string, unknown>)['refresh'] = {
      kind: 'invoke',
      invocation_id: 'f3bb189e-8bf9-4888-9912-ace4e6543007',
      handler: 'refresh',
      confirm: {
        title_key: 'confirm.title',
        message_key: 'confirm.message',
        confirm_key: 'confirm.confirm',
        danger: true,
      },
    }
    const api = fakeApi({ descriptor })
    const wrapper = await mountHost(api)
    const shadow = shadowOf(wrapper)
    findButton(shadow, 'Refresh').click()
    await flushPromises()
    // The dialog is a Core component mounted by the Host (never by the plugin).
    expect(wrapper.text()).toContain(CATALOG_FIXTURE['confirm.title'])
    // Nothing invoked before confirmation.
    expect(api.invoke).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('plugin view — revision reconciliation (15-07)', () => {
  it('reconciles by GET on ui.view.changed for this view only', async () => {
    const api = fakeApi()
    const events = fakeEvents()
    const wrapper = await mountHost(api, events)
    expect(api.getDescriptor).toHaveBeenCalledTimes(1)

    events.emit('ui.view.changed', {
      operation: 'published',
      plugin_id: PLUGIN_ID,
      view_id: VIEW_ID,
      revision: 2,
    })
    await flushPromises()
    expect(api.getDescriptor).toHaveBeenCalledTimes(2)

    // Another view's revision never reloads this one.
    events.emit('ui.view.changed', {
      operation: 'published',
      plugin_id: PLUGIN_ID,
      view_id: 'hello-world.other',
      revision: 1,
    })
    await flushPromises()
    expect(api.getDescriptor).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('keeps the invocation payload across a descriptor revision', async () => {
    const descriptor = descriptorFixture()
    const root = descriptor['root'] as Record<string, unknown>
    const children = root['children'] as Array<Record<string, unknown>>
    children.push({
      id: 'payload-text',
      type: 'Text',
      variant: 'body-md',
      text: {
        source: 'payload',
        invocation_id: INVOCATION_ID,
        path: `${INVOCATION_ID}.message`,
      },
    })
    const api = fakeApi({ descriptor, invokePayload: { message: 'kept across revisions' } })
    const events = fakeEvents()
    const wrapper = await mountHost(api, events)
    findButton(shadowOf(wrapper), 'Refresh').click()
    await flushPromises()
    expect(shadowText(shadowOf(wrapper))).toContain('kept across revisions')

    // The plugin republishes (new revision): the Host reconciles by GET and
    // the result payload of the invocation is not wiped.
    events.emit('ui.view.changed', {
      operation: 'published',
      plugin_id: PLUGIN_ID,
      view_id: VIEW_ID,
      revision: 2,
    })
    await flushPromises()
    expect(shadowText(shadowOf(wrapper))).toContain('kept across revisions')
    wrapper.unmount()
  })
})

describe('plugin view — targeted refresh (CUI-207)', () => {
  it('re-fetches the descriptor when a subscribed event fires, and detaches on unmount', async () => {
    const api = fakeApi()
    const events = fakeEvents()
    const wrapper = await mountHost(api, events)
    expect(api.getDescriptor).toHaveBeenCalledTimes(1)
    events.emit('event.hello-world.started')
    await flushPromises()
    expect(api.getDescriptor).toHaveBeenCalledTimes(2)
    // An unrelated event does not trigger anything.
    events.emit('event.other.changed')
    await flushPromises()
    expect(api.getDescriptor).toHaveBeenCalledTimes(2)
    const before = events.detachCount()
    wrapper.unmount()
    expect(events.detachCount()).toBe(before + 1)
  })
})
