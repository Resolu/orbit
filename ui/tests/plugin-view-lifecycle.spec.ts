/**
 * Prompt 04-07 — lifecycle of a plugin view (retrait en direct, CUI-504 /
 * CUI-1505) and disabled cross-links (CUI-1506).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { computed, defineComponent, h } from 'vue'
import { createPinia, setActivePinia } from 'pinia'

import PluginDetailPage from '@/components/plugins/PluginDetailPage.vue'
import RouteView from '@/components/pages/RouteView.vue'
import type { PluginDetailEventsConnection } from '@/composables/usePluginDetail'
import { translate } from '@/i18n'
import type { CoreEventsConnectionState } from '@/services/core-events'
import { resolvePath } from '@/services/router'
import { HttpViewDescriptorApi } from '@/services/view-descriptors'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { PluginDetail, PluginHealthReport, UiEventEnvelope } from '@/types/core-api'
import { PLUGIN_ID, descriptorFixture, fakeApi, viewFixture } from './plugin-view-fixtures'

const nowIso = '2026-12-02T12:00:00Z'

function detailFixture(state: 'active' | 'disabled'): PluginDetail {
  return {
    plugin_id: PLUGIN_ID,
    name: 'Hello World',
    version: '1.0.0',
    state,
    cause: null,
    execution_mode: 'inprocess',
    installed_at: nowIso,
    state_changed_at: nowIso,
    transition_in_progress: false,
    error_cause: null,
    active_registrations: ['view:main'],
    recent_events: [],
    load_warnings: [],
    partial_unload: false,
    partial_unload_message: null,
    views: [
      {
        view_id: 'main',
        label: 'Main',
        icon: 'puzzle',
        route: '/plugins/hello-world/main',
        section: 'general',
        permission: null,
        title: null,
        description: null,
        ui_version: '1.0',
      },
    ],
    data: { data_dir_exists: true, size_bytes: 2048 },
    manifest: {
      description: 'A greeting plugin',
      author: 'Orbit Team',
      license: 'MIT',
      homepage: null,
      execution_mode: 'inprocess',
      orbit_min: '1.0',
      orbit_max: null,
      sdk_min: '1.0',
      capabilities: [],
      recommended_permissions: [],
      recommended_tools: [],
      config_schema_path: null,
    },
  }
}

function healthFixture(): PluginHealthReport {
  return {
    plugin_id: PLUGIN_ID,
    status: 'ok',
    state: 'active',
    timestamp: nowIso,
    history: [],
  }
}

const Harness = defineComponent({
  setup() {
    const router = useRouterStore()
    const navigation = useNavigationStore()
    const route = computed(() => resolvePath(router.path, navigation.views))
    return () => h(RouteView, { route: route.value })
  },
})

beforeEach(() => {
  setActivePinia(createPinia())
  document.body.innerHTML = ''
})

describe('plugin view — retrait en direct (CUI-504/1505)', () => {
  it('replaces a live-removed view by the banner + replacement screen', async () => {
    const router = useRouterStore()
    const navigation = useNavigationStore()
    navigation.setViews([viewFixture()])
    router.setPath('/plugins/hello-world/main', { history: 'none' })

    const wrapper = mount(Harness, { attachTo: document.body })
    await flushPromises()
    // The view is registered: the host renders (loading or ready, no
    // "unavailable" screen yet).
    expect(wrapper.text()).not.toContain(
      translate('pluginView.unavailable.removedTitle', { plugin: 'Hello World' }),
    )

    // The UiBridge publishes the removal (CUI-504): immediate purge.
    navigation.applyEvent({
      operation: 'removed',
      plugin_id: PLUGIN_ID,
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
    await flushPromises()
    expect(wrapper.text()).toContain(
      translate('pluginView.unavailable.removedTitle', { plugin: 'Hello World' }),
    )
    // The CUI-1505 banner with its recovery actions.
    expect(wrapper.text()).toContain(
      translate('pluginView.banner.disabled', { plugin: 'Hello World' }),
    )
    // Nothing of the plugin content remains in the document.
    expect(wrapper.text()).not.toContain('Hello from Orbit!')
    wrapper.unmount()
  })

  it('keeps the replacement screen when several views of the plugin are removed', async () => {
    const router = useRouterStore()
    const navigation = useNavigationStore()
    navigation.setViews([
      viewFixture(),
      { ...viewFixture(), viewId: 'hello-world.second', route: '/plugins/hello-world/second' },
    ])
    router.setPath('/plugins/hello-world/main', { history: 'none' })

    const wrapper = mount(Harness, { attachTo: document.body })
    await flushPromises()

    const removal = (viewId: string, route: string) => ({
      operation: 'removed',
      plugin_id: PLUGIN_ID,
      view_id: viewId,
      label: 'Main',
      icon: null,
      route,
      section: 'general',
      permission: null,
      title: null,
      description: null,
      shortcuts: [],
      ui_version: '1.0',
    })
    // The view the user is on is removed first, another one last: the older
    // single-slot memory lost the current route (15-11 E2E).
    navigation.applyEvent(removal('hello-world.main', '/plugins/hello-world/main'))
    navigation.applyEvent(removal('hello-world.second', '/plugins/hello-world/second'))
    await flushPromises()

    expect(wrapper.text()).toContain(
      translate('pluginView.unavailable.removedTitle', { plugin: 'Hello World' }),
    )
    wrapper.unmount()
  })

  it('remounts the host when switching from a web view to a declarative one', async () => {
    const router = useRouterStore()
    const navigation = useNavigationStore()
    navigation.setViews([
      {
        ...viewFixture(),
        viewId: 'hello-world.web',
        route: '/plugins/hello-world/web',
        renderer: 'web',
        webEntry: 'index.html',
      },
      viewFixture(),
    ])
    router.setPath('/plugins/hello-world/web', { history: 'none' })
    const spy = vi
      .spyOn(HttpViewDescriptorApi.prototype, 'getDescriptor')
      .mockResolvedValue(descriptorFixture() as never)

    const wrapper = mount(Harness, { attachTo: document.body })
    await flushPromises()
    // The web view never fetches a descriptor (WEB-002).
    expect(spy).not.toHaveBeenCalled()

    router.setPath('/plugins/hello-world/main', { history: 'none' })
    await flushPromises()
    // Before 15-11 the same host instance was reused: onMounted had already
    // run for the web view, so the declarative view stayed "Loading view…".
    expect(spy).toHaveBeenCalled()
    spy.mockRestore()
    wrapper.unmount()
  })

  it('shows the disabled banner + replacement screen when the plugin is deactivated in place', async () => {
    const router = useRouterStore()
    const navigation = useNavigationStore()
    navigation.setViews([viewFixture()])
    router.setPath('/plugins/hello-world/main', { history: 'none' })
    const api = fakeApi()

    const wrapper = mount(Harness, { attachTo: document.body })
    await flushPromises()

    navigation.setPluginState(PLUGIN_ID, 'disabled')
    await flushPromises()
    expect(wrapper.text()).toContain(
      translate('pluginView.unavailable.disabledTitle', { plugin: 'Hello World' }),
    )
    expect(wrapper.text()).toContain(
      translate('pluginView.banner.disabled', { plugin: 'Hello World' }),
    )
    expect(api.invoke).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('plugin view — disabled cross-links (CUI-1506)', () => {
  it('disables the plugin detail view links while the plugin is inactive', async () => {
    const api = {
      getPlugin: vi.fn(() => Promise.resolve(detailFixture('disabled'))),
      getPluginHealth: vi.fn(() => Promise.resolve(healthFixture())),
      activate: vi.fn(() => Promise.resolve({})),
      deactivate: vi.fn(() => Promise.resolve({})),
      stop: vi.fn(() => Promise.resolve({})),
      resume: vi.fn(() => Promise.resolve({})),
      uninstall: vi.fn(() => Promise.resolve({})),
      purgeData: vi.fn(() => Promise.resolve({})),
    }
    const wrapper = mount(PluginDetailPage, {
      props: {
        pluginId: PLUGIN_ID,
        api: api as unknown as never,
      },
      attachTo: document.body,
    })
    await flushPromises()

    // Open the Views tab.
    const tabs = wrapper.findAll('button')
    const viewsTab = tabs.find(
      (candidate) => candidate.text() === translate('plugins.detail.tab.views'),
    )
    if (viewsTab === undefined) throw new Error('Views tab not rendered')
    await viewsTab.trigger('click')
    await flushPromises()

    const links = wrapper.findAll('.detail__view-link')
    expect(links.length).toBeGreaterThan(0)
    for (const link of links) {
      expect(link.attributes('disabled')).toBeDefined()
      expect(link.attributes('title')).toBe(translate('plugins.detail.views.disabledTooltip'))
    }
    wrapper.unmount()
  })

  it('keeps the plugin detail view links active while the plugin runs', async () => {
    const api = {
      getPlugin: vi.fn(() => Promise.resolve(detailFixture('active'))),
      getPluginHealth: vi.fn(() => Promise.resolve(healthFixture())),
      activate: vi.fn(() => Promise.resolve({})),
      deactivate: vi.fn(() => Promise.resolve({})),
      stop: vi.fn(() => Promise.resolve({})),
      resume: vi.fn(() => Promise.resolve({})),
      uninstall: vi.fn(() => Promise.resolve({})),
      purgeData: vi.fn(() => Promise.resolve({})),
    }
    const wrapper = mount(PluginDetailPage, {
      props: {
        pluginId: PLUGIN_ID,
        api: api as unknown as never,
      },
      attachTo: document.body,
    })
    await flushPromises()
    const tabs = wrapper.findAll('button')
    const viewsTab = tabs.find(
      (candidate) => candidate.text() === translate('plugins.detail.tab.views'),
    )
    if (viewsTab === undefined) throw new Error('Views tab not rendered')
    await viewsTab.trigger('click')
    await flushPromises()
    for (const link of wrapper.findAll('.detail__view-link')) {
      expect(link.attributes('disabled')).toBeUndefined()
    }
    wrapper.unmount()
  })
})

describe('plugin view — production events transport (WebSocket, 04-07 §5.6)', () => {
  it('feeds the navigation registry from the single /api/core/events WebSocket', async () => {
    const { createCoreNavigationSource } = await import('@/services/navigation-events')
    interface TestSocket {
      url: string
      send(data: string): void
      close(code?: number, reason?: string): void
      onopen: ((event?: unknown) => void) | null
      onmessage: ((event: { data: unknown }) => void) | null
      onclose: ((event?: unknown) => void) | null
      onerror: ((event?: unknown) => void) | null
    }
    const sockets: TestSocket[] = []
    const factory = (url: string): TestSocket => {
      const socket: TestSocket = {
        url,
        send(data: string) {
          void data
        },
        close() {},
        onopen: null,
        onmessage: null,
        onclose: null,
        onerror: null,
      }
      sockets.push(socket)
      return socket
    }

    const received: Array<{ operation: string; view_id: string }> = []
    const source = createCoreNavigationSource('ws://core/api/core/events', factory)
    const detach = source.subscribe((event) => {
      received.push({ operation: event.operation, view_id: event.view_id })
    })

    // The client opened the socket; the server pushes a navigation event.
    const socket = sockets[0]
    if (socket === undefined) throw new Error('the transport did not open a WebSocket')
    expect(socket.url).toBe('ws://core/api/core/events?token=')
    socket.onopen?.()
    socket.onmessage?.({
      data: JSON.stringify({
        seq: 1,
        type: 'ui.navigation.changed',
        ts: nowIso,
        payload: {
          operation: 'removed',
          plugin_id: PLUGIN_ID,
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
        },
      }),
    })
    expect(received).toEqual([{ operation: 'removed', view_id: 'hello-world.main' }])

    // Unrelated events are dropped before the registry (CUI-202).
    socket.onmessage?.({
      data: JSON.stringify({
        seq: 2,
        type: 'plugin.hello-world.state.changed',
        ts: nowIso,
        payload: { plugin_id: PLUGIN_ID, new_state: 'stopped' },
      }),
    })
    expect(received).toHaveLength(1)

    detach()
  })
})

describe('plugin view — descriptor payload coherence', () => {
  it('keeps the fixture valid and the view_id bound to the plugin namespace', () => {
    const descriptor = descriptorFixture()
    expect(descriptor['view_id']).toBe('hello-world.main')
    expect(descriptor['format']).toBe('orbit.view/1')
  })
})

describe('plugin view — events envelope typing', () => {
  it('accepts a UiEventEnvelope-shaped payload on the seam', () => {
    const envelope: UiEventEnvelope = {
      seq: 1,
      type: 'event.hello-world.started',
      ts: nowIso,
      payload: { plugin_id: PLUGIN_ID },
    }
    expect(envelope.type).toBe('event.hello-world.started')
  })
})

// The events seam type is consumed structurally by the host component.
export type { PluginDetailEventsConnection, CoreEventsConnectionState }
