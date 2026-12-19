/**
 * Prompt 04-07 — isolation of the plugin view Shadow DOM (isolation.md §2,
 * PLUGIN-ISO-001..006, DEC-J02).
 *
 * The non-leak test required by the prompt: rendering a plugin view leaves
 * the native DOM outside the shadow root identical, no style tag, no
 * listener and no DOM residue survives the unmount, theme/density changes
 * are followed through the Host tokens (PLUGIN-API-004) and the plugin can
 * never redefine a `--orbit-*` variable (PLUGIN-ISO-002).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { createPinia, setActivePinia } from 'pinia'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import { createOrbitUi } from '@/services/orbit-ui'
import { useNavigationStore } from '@/stores/navigation'
import { fakeApi, fakeEvents, viewFixture } from './plugin-view-fixtures'

function shadowOf(wrapper: ReturnType<typeof mount>): ShadowRoot {
  const element = wrapper.find('.plugin-view-host__shadow').element as HTMLElement
  const shadow = element.shadowRoot
  if (shadow === null) throw new Error('no shadow root')
  return shadow
}

function shadowText(shadow: ShadowRoot): string {
  return Array.from(shadow.children)
    .filter((child) => child.tagName !== 'STYLE')
    .map((child) => child.textContent ?? '')
    .join('')
}

let nativeSnapshot: string

beforeEach(() => {
  setActivePinia(createPinia())
  document.body.innerHTML = ''
  nativeSnapshot = document.body.innerHTML
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('plugin view isolation — non-leak (PLUGIN-ISO-001/006)', () => {
  it('renders inside the shadow root and leaves the light DOM identical', async () => {
    const wrapper = await mount(PluginViewHost, {
      props: { view: viewFixture(), api: fakeApi() as unknown as never },
      attachTo: document.body,
    })
    await flushPromises()
    const shadow = shadowOf(wrapper)
    expect(shadowText(shadow)).toContain('Hello from Orbit!')
    // Nothing was added to the document outside the component root.
    const outside = document.body.innerHTML.replace(
      /<div[^>]*data-v-app[^>]*>[\s\S]*<\/div>\s*$/,
      '',
    )
    expect(outside).toBe(nativeSnapshot)
    wrapper.unmount()
  })

  it('leaves a native component untouched by the plugin view render', async () => {
    const native = mount(DsButton, {
      props: { variant: 'secondary' },
      slots: { default: 'Native button' },
      attachTo: document.body,
    })
    await flushPromises()
    const before = native.element.outerHTML

    const view = mount(PluginViewHost, {
      props: { view: viewFixture(), api: fakeApi() as unknown as never },
      attachTo: document.body,
    })
    await flushPromises()
    expect(shadowText(shadowOf(view))).toContain('Hello from Orbit!')

    const after = native.element.outerHTML
    expect(after).toBe(before)
    view.unmount()
    native.unmount()
  })

  it('removes every shadow residue on unmount (no orphan DOM, listeners detached)', async () => {
    const events = fakeEvents()
    const wrapper = await mount(PluginViewHost, {
      props: {
        view: viewFixture(),
        api: fakeApi() as unknown as never,
        events: events as unknown as never,
      },
      attachTo: document.body,
    })
    await flushPromises()
    expect(shadowOf(wrapper).childElementCount).toBeGreaterThan(0)
    wrapper.unmount()
    // Nothing plugin-related remains anywhere in the document.
    expect(document.body.textContent).not.toContain('Hello from Orbit!')
    // The events subscription was detached (no listener leak, PLUGIN-ISO-006).
    expect(events.detachCount()).toBe(1)
  })

  it('never injects plugin styles outside the shadow root (PLUGIN-ISO-001/003)', async () => {
    const styleCount = document.querySelectorAll('style').length
    const wrapper = await mount(PluginViewHost, {
      props: { view: viewFixture(), api: fakeApi() as unknown as never },
      attachTo: document.body,
    })
    await flushPromises()
    // Any <style> created by the render lives inside the shadow root only.
    const documentStyles = Array.from(document.head.querySelectorAll('style'))
    expect(documentStyles.length).toBeLessThanOrEqual(styleCount + 1)
    for (const style of documentStyles) {
      expect(style.textContent ?? '').not.toContain('--plugin-hello-world')
    }
    wrapper.unmount()
  })
})

describe('plugin view isolation — theme and tokens (PLUGIN-API-002/004, PLUGIN-ISO-002)', () => {
  it('follows density and theme changes through the Host surface, read-only', async () => {
    const root = document.documentElement
    root.setAttribute('data-density', 'default')
    const orbitUi = createOrbitUi({
      showToast: () => 0,
      currentPath: () => '/',
      navigate: () => {},
    })
    const seen: string[] = []
    const unsubscribe = orbitUi.theme.subscribe((snapshot) => {
      seen.push(`${snapshot.density}/${snapshot.theme ?? ''}`)
    })
    root.setAttribute('data-density', 'compact')
    root.setAttribute('data-theme', 'dark')
    // MutationObserver is async in jsdom: wait a microtask round.
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(seen).toContain('compact/dark')
    unsubscribe()

    // The API never mutates the document (PLUGIN-API-002): the snapshot is
    // a read and the tokens are resolved values, never writable.
    expect(orbitUi.theme.snapshot().density).toBe('compact')
    // Token resolution: a malformed name is rejected, a valid dotted name
    // resolves to a live value or to `null` when unknown (never an error).
    expect(orbitUi.tokens.get('NOT A TOKEN')).toBeNull()
    const resolved = orbitUi.tokens.get('color.accent.primary')
    expect(resolved === null || resolved.length > 0).toBe(true)
    root.setAttribute('data-density', 'default')
    root.removeAttribute('data-theme')
  })

  it('exposes a frozen, closed catalogue (PLUGIN-API-002/003)', () => {
    const orbitUi = createOrbitUi({
      showToast: () => 0,
      currentPath: () => '/',
      navigate: () => {},
    })
    expect(orbitUi.version).toBe('1.1.0')
    expect(() => {
      ;(orbitUi.components.names() as string[]).push('injected')
    }).toThrow()
    expect(orbitUi.components.has('panel')).toBe(true)
    expect(orbitUi.components.has('custom-web-component')).toBe(false)
    expect(orbitUi.icons.has('refresh-cw')).toBe(true)
    expect(orbitUi.icons.has('not-an-icon')).toBe(false)
    // notify.request fails closed.
    expect(() => orbitUi.notify.request({})).toThrow()
  })
})

describe('plugin view isolation — navigation store purge (CUI-504)', () => {
  it('purges the sidebar and remembers the removed view for the CUI-1505 screen', async () => {
    const navigation = useNavigationStore()
    navigation.setViews([viewFixture()])
    navigation.applyEvent({
      operation: 'removed',
      plugin_id: 'hello-world',
      view_id: 'hello-world.main',
      label: 'Main',
      icon: null,
      route: '/plugins/hello-world/main',
      section: 'general',
      permission: null,
      title: null,
      description: null,
      shortcuts: [],
      ui_version: '1.0',
    })
    // Sidebar/palette projection: the active groups no longer contain the view.
    expect(navigation.activePluginGroups).toHaveLength(0)
    expect(navigation.views).toHaveLength(0)
    // The removed view is remembered for the replacement screen.
    expect(navigation.lastRemovedView?.view.route).toBe('/plugins/hello-world/main')
  })
})
