/**
 * Prompt 15-04 — sandboxed web view host, web session client and mode switch.
 *
 * Real component mounts in jsdom: iframe attributes, nonce fragment, no token
 * in the URL/DOM, session creation/renewal/deletion, handshake deadline,
 * theme forwarding, error states and the CUI-1505 replacement.
 */
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import PluginWebViewHost from '@/components/plugin-view/PluginWebViewHost.vue'
import { translate } from '@/i18n'
import { AUTH_TOKEN_STORAGE_KEY } from '@/services/auth-token'
import type { WebBridgeHandle, WebBridgeOptions } from '@/services/web-bridge'
import {
  HttpWebSessionApi,
  WebSessionError,
  type WebSession,
  type WebSessionApi,
} from '@/services/web-session'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useShellStore } from '@/stores/shell'
import type { PluginView } from '@/types/navigation'

const TICKET = 'A'.repeat(43)
const SESSION_ID = 'ws_0123456789abcdef0123456789abcdef'

function webView(options: { entry?: string | null; title?: string | null } = {}): PluginView {
  const base: PluginView = {
    viewId: 'demo.main',
    pluginId: 'demo',
    pluginLabel: 'Demo Plugin',
    label: 'Main',
    icon: 'puzzle',
    route: '/plugins/demo/main',
    section: 'general',
    permission: null,
    title: options.title === undefined ? 'Demo Main' : options.title,
    description: null,
    shortcuts: [],
    uiVersion: '1.1.0',
    renderer: 'web',
  }
  if (options.entry === null) return base
  return { ...base, webEntry: options.entry ?? 'index.html' }
}

function sessionFixture(overrides: Partial<WebSession> = {}): WebSession {
  return {
    sessionId: SESSION_ID,
    ticket: TICKET,
    expiresAt: '2026-12-18T12:15:00Z',
    renewAfterSeconds: 300,
    entryPath: 'index.html',
    bridgeVersion: '1',
    bridgeCapabilities: [],
    ...overrides,
  }
}

function fakeSessionApi() {
  return {
    create: vi.fn(async () => sessionFixture()),
    renew: vi.fn(async () => ({ expiresAt: '2026-12-18T12:20:00Z' })),
    close: vi.fn(async () => undefined),
  }
}

function fakeBridgeFactory() {
  let captured: WebBridgeOptions | null = null
  const handle: WebBridgeHandle = {
    start: vi.fn(),
    resetHandshake: vi.fn(),
    notify: vi.fn(() => true),
    request: vi.fn(async () => ({})),
    dispose: vi.fn(),
    connected: true,
  }
  const factory = (options: WebBridgeOptions): WebBridgeHandle => {
    captured = options
    return handle
  }
  return { factory, handle, options: () => captured }
}

type SessionApiDouble = ReturnType<typeof fakeSessionApi>

async function mountWebHost(
  options: { view?: PluginView; api?: SessionApiDouble; bridge?: ReturnType<typeof fakeBridgeFactory> } = {},
) {
  const api = options.api ?? fakeSessionApi()
  const bridge = options.bridge ?? fakeBridgeFactory()
  const wrapper = mount(PluginWebViewHost, {
    props: {
      view: options.view ?? webView(),
      sessionApi: api as unknown as WebSessionApi,
      bridgeFactory: bridge.factory,
    },
    attachTo: document.body,
  })
  await flushPromises()
  return { wrapper, api, bridge }
}

/** Drain microtasks without `flushPromises` (which needs real timers). */
async function settle(): Promise<void> {
  for (let index = 0; index < 10; index += 1) await Promise.resolve()
  await nextTick()
}

afterEach(() => {
  vi.useRealTimers()
})

describe('iframe attributes (15-01 §4.2)', () => {
  it('mounts sandbox="allow-scripts" only, every permission refused, no token in the URL', async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, 'loopback-secret-token')
    const { wrapper } = await mountWebHost()
    const iframe = wrapper.find('iframe')
    expect(iframe.exists()).toBe(true)
    expect(iframe.attributes('sandbox')).toBe('allow-scripts')
    expect(iframe.attributes('sandbox')).not.toContain('allow-same-origin')
    const allow = iframe.attributes('allow') ?? ''
    for (const feature of [
      'camera',
      'microphone',
      'geolocation',
      'clipboard-read',
      'clipboard-write',
      'fullscreen',
    ]) {
      expect(allow).toContain(`${feature} 'none'`)
    }
    expect(iframe.attributes('referrerpolicy')).toBe('no-referrer')
    expect(iframe.attributes('loading')).toBe('eager')
    expect(iframe.attributes('title')).toContain('Demo Main')
    expect(iframe.attributes('name')).toBeUndefined()
    expect(iframe.attributes('tabindex')).toBeUndefined()

    const src = iframe.attributes('src') ?? ''
    expect(src).toMatch(
      new RegExp(`^/api/plugins/demo/ui/web/${TICKET}/index\\.html#orbit=[A-Za-z0-9_-]{22}$`),
    )
    expect(src).not.toContain('loopback-secret-token')
    expect(src).not.toMatch(/[?&]token=/)

    expect(wrapper.text()).toContain('Plugin content')
    expect(wrapper.find('h1').text()).toBe('Demo Main')
  })

  it('bounds the iframe height on ui.resize', async () => {
    const { wrapper, bridge } = await mountWebHost()
    bridge.options()?.onResize?.(5_000)
    await nextTick()
    expect(wrapper.find('iframe').attributes('style')).toContain('height: 4000px')
    bridge.options()?.onResize?.(10)
    await nextTick()
    expect(wrapper.find('iframe').attributes('style')).toContain('height: 120px')
  })

  it('shows an unavailable screen without an iframe when no entry page exists', async () => {
    const { wrapper, api } = await mountWebHost({ view: webView({ entry: null }) })
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(wrapper.text()).toContain(translate('pluginWeb.error.noEntry.title'))
    expect(api.create).not.toHaveBeenCalled()
  })
})

describe('bridge services (15-05)', () => {
  it('forwards the declared capabilities and the service table to the bridge', async () => {
    const api = fakeSessionApi()
    api.create.mockResolvedValueOnce(
      sessionFixture({ bridgeCapabilities: ['notify', 'navigate'] }),
    )
    const bridge = fakeBridgeFactory()
    await mountWebHost({ api, bridge })
    const options = bridge.options()
    expect(options?.capabilities).toEqual(['notify', 'navigate'])
    expect(Object.keys(options?.handlers ?? {})).toEqual(
      expect.arrayContaining(['navigate', 'notify.toast', 'dialog.confirm', 'events.subscribe']),
    )
  })
})

describe('session lifecycle (15-01 §5.3/§5.4)', () => {
  it('renews while displayed then deletes the session and disposes the bridge on unmount', async () => {
    vi.useFakeTimers()
    const api = fakeSessionApi()
    const bridge = fakeBridgeFactory()
    const wrapper = mount(PluginWebViewHost, {
      props: {
        view: webView(),
        sessionApi: api as unknown as WebSessionApi,
        bridgeFactory: bridge.factory,
      },
      attachTo: document.body,
    })
    await settle()
    expect(api.create).toHaveBeenCalledWith('demo', 'demo.main')
    bridge.options()?.onReady?.({
      session_id: SESSION_ID,
      plugin_id: 'demo',
      view_id: 'demo.main',
      bridge_version: '1',
      locale: 'en',
      theme: { mode: 'dark', density: 'default', reduced_motion: false, contrast: 'normal', tokens: [] },
      capabilities: [],
      limits: { max_message_bytes: 65_536, max_requests_per_second: 50, max_pending_requests: 32 },
    })
    await vi.advanceTimersByTimeAsync(300_000)
    expect(api.renew).toHaveBeenCalledWith('demo', 'demo.main', SESSION_ID)
    wrapper.unmount()
    expect(bridge.handle.dispose).toHaveBeenCalledWith('host-unmount')
    expect(api.close).toHaveBeenCalledWith('demo', 'demo.main', SESSION_ID)
  })

  it('turns a renewal failure into a local error with retry (new session)', async () => {
    vi.useFakeTimers()
    const api = fakeSessionApi()
    api.renew.mockRejectedValueOnce(new WebSessionError('NOT_FOUND', 'gone', 404))
    const bridge = fakeBridgeFactory()
    const wrapper = mount(PluginWebViewHost, {
      props: {
        view: webView(),
        sessionApi: api as unknown as WebSessionApi,
        bridgeFactory: bridge.factory,
      },
      attachTo: document.body,
    })
    await settle()
    bridge.options()?.onReady?.({
      session_id: SESSION_ID,
      plugin_id: 'demo',
      view_id: 'demo.main',
      bridge_version: '1',
      locale: 'en',
      theme: { mode: 'dark', density: 'default', reduced_motion: false, contrast: 'normal', tokens: [] },
      capabilities: [],
      limits: { max_message_bytes: 65_536, max_requests_per_second: 50, max_pending_requests: 32 },
    })
    await vi.advanceTimersByTimeAsync(300_000)
    await settle()
    expect(wrapper.text()).toContain(translate('pluginWeb.error.renew.title'))
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  it('shows the handshake error after 10 s without ui.ready', async () => {
    vi.useFakeTimers()
    const api = fakeSessionApi()
    const bridge = fakeBridgeFactory()
    const wrapper = mount(PluginWebViewHost, {
      props: {
        view: webView(),
        sessionApi: api as unknown as WebSessionApi,
        bridgeFactory: bridge.factory,
      },
      attachTo: document.body,
    })
    await settle()
    expect(wrapper.find('iframe').exists()).toBe(true)
    await vi.advanceTimersByTimeAsync(10_000)
    await settle()
    expect(wrapper.text()).toContain(translate('pluginWeb.error.handshake.title'))
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(bridge.handle.dispose).toHaveBeenCalled()
    expect(api.close).toHaveBeenCalled()
  })

  it('shows a retry with a connection link on 401', async () => {
    const api = fakeSessionApi()
    api.create.mockRejectedValueOnce(
      new WebSessionError('UNAUTHENTICATED', 'no token', 401),
    )
    const { wrapper } = await mountWebHost({ api })
    expect(wrapper.text()).toContain(translate('pluginWeb.error.auth.title'))
    const router = useRouterStore()
    const action = wrapper
      .findAll('button')
      .find((button) => button.text().includes(translate('pluginWeb.error.auth.action')))
    expect(action).toBeDefined()
    await action?.trigger('click')
    expect(router.path).toBe('/settings/connection')
  })
})

describe('theme forwarding (15-01 §7)', () => {
  it('sends theme.changed when the density changes', async () => {
    const { bridge } = await mountWebHost()
    document.documentElement.dataset['density'] = 'compact'
    useShellStore().setDensity('compact')
    await nextTick()
    expect(bridge.handle.notify).toHaveBeenCalledWith(
      'theme.changed',
      expect.objectContaining({
        theme: expect.objectContaining({ density: 'compact' }),
      }),
    )
    delete document.documentElement.dataset['density']
  })
})

describe('mode selection in PluginViewHost (15-04 §5.1)', () => {
  it('keeps the declarative pipeline for a view without renderer', async () => {
    const api = {
      getDescriptor: vi.fn(async () => ({})),
      getI18nCatalog: vi.fn(async () => ({})),
      invoke: vi.fn(),
    }
    mount(PluginViewHost, {
      props: {
        view: { ...webView(), renderer: 'declarative' },
        api: api as never,
        events: { subscribe: () => () => undefined },
      },
    })
    await flushPromises()
    expect(api.getDescriptor).toHaveBeenCalledWith('demo', 'demo.main')
  })

  it('replaces a web view with the CUI-1505 screen when its plugin is disabled', async () => {
    const wrapper = mount(PluginViewHost, {
      props: { view: webView() },
      slots: { unavailable: '<div data-unavailable>plugin gone</div>' },
      global: {
        stubs: { PluginWebViewHost: { template: '<div data-web-host />' } },
      },
    })
    await flushPromises()
    expect(wrapper.find('[data-web-host]').exists()).toBe(true)
    useNavigationStore().setPluginState('demo', 'disabled')
    await nextTick()
    expect(wrapper.find('[data-web-host]').exists()).toBe(false)
    expect(wrapper.find('[data-unavailable]').exists()).toBe(true)
  })
})

describe('HttpWebSessionApi', () => {
  function response(status: number, body: unknown): Response {
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
    } as unknown as Response
  }

  it('opens, renews and deletes with the loopback token and no ticket in the URL', async () => {
    const calls: { url: string; method: string; authorization: string | null }[] = []
    const fetchImpl = (async (url: string, init: { method?: string; headers?: Headers }) => {
      calls.push({
        url,
        method: init.method ?? 'GET',
        authorization: new Headers(init.headers).get('Authorization'),
      })
      if (init.method === 'DELETE') return response(204, null)
      if (String(url).endsWith('/renew'))
        return response(200, { expires_at: '2026-12-18T12:20:00Z' })
      return response(201, {
        session_id: SESSION_ID,
        ticket: TICKET,
        expires_at: '2026-12-18T12:15:00Z',
        renew_after_seconds: 300,
        entry_path: 'index.html',
        bridge_version: '1',
        bridge: ['theme', 'notify', 'navigate'],
      })
    }) as unknown as typeof fetch
    const api = new HttpWebSessionApi({
      baseUrl: '/api/plugins',
      fetchImpl,
      tokenProvider: () => 'secret',
    })
    const session = await api.create('demo', 'demo.main')
    expect(session).toEqual(
      sessionFixture({ bridgeCapabilities: ['theme', 'notify', 'navigate'] }),
    )
    await api.renew('demo', 'demo.main', SESSION_ID)
    await api.close('demo', 'demo.main', SESSION_ID)

    expect(calls.map((call) => call.method)).toEqual(['POST', 'POST', 'DELETE'])
    expect(calls[0]?.url).toBe('/api/plugins/demo/ui/views/main/web-session')
    expect(calls[1]?.url).toBe(
      `/api/plugins/demo/ui/views/main/web-session/${SESSION_ID}/renew`,
    )
    expect(calls[2]?.url).toBe(`/api/plugins/demo/ui/views/main/web-session/${SESSION_ID}`)
    for (const call of calls) {
      expect(call.authorization).toBe('Bearer secret')
      expect(call.url).not.toContain(TICKET)
    }
  })

  it('maps 401, 409 and an invalid answer to typed errors', async () => {
    const unauthorized = new HttpWebSessionApi({
      fetchImpl: (async () => response(401, {})) as unknown as typeof fetch,
      tokenProvider: () => null,
    })
    await expect(unauthorized.create('demo', 'demo.main')).rejects.toMatchObject({
      code: 'UNAUTHENTICATED',
      status: 401,
    })

    const conflict = new HttpWebSessionApi({
      fetchImpl: (async () =>
        response(409, { details: { reason: 'PLUGIN_INACTIVE' } })) as unknown as typeof fetch,
      tokenProvider: () => 'token',
    })
    await expect(conflict.create('demo', 'demo.main')).rejects.toMatchObject({
      code: 'CONFLICT',
      reason: 'PLUGIN_INACTIVE',
    })

    const malformed = new HttpWebSessionApi({
      fetchImpl: (async () => response(201, { session_id: 'x' })) as unknown as typeof fetch,
      tokenProvider: () => 'token',
    })
    await expect(malformed.create('demo', 'demo.main')).rejects.toMatchObject({
      code: 'INVALID_RESPONSE',
    })
  })

  it('maps an unreachable Core to NETWORK without leaking the ticket', async () => {
    const api = new HttpWebSessionApi({
      fetchImpl: (async () => {
        throw new Error('offline')
      }) as unknown as typeof fetch,
      tokenProvider: () => 'token',
    })
    await expect(api.create('demo', 'demo.main')).rejects.toMatchObject({ code: 'NETWORK' })
  })
})
