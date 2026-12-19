import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DesktopCoreControl from '@/components/DesktopCoreControl.vue'

type Handler = (args?: Record<string, unknown>) => unknown

function installBridge(handlers: Record<string, Handler>) {
  const invoke = vi.fn(async (command: string, args?: Record<string, unknown>) => {
    const handler = handlers[command]
    if (handler === undefined) throw new Error(`unexpected host command: ${command}`)
    return handler(args)
  })
  window.__TAURI_INTERNALS__ = {
    invoke: invoke as unknown as <T>(command: string, args?: Record<string, unknown>) => Promise<T>,
  }
  return invoke
}

function stubHealthFetch(options?: { reachable?: boolean; version?: string; failNetwork?: boolean }) {
  const reachable = options?.reachable ?? false
  const version = options?.version ?? '0.5.0'
  const failNetwork = options?.failNetwork ?? false
  const fetchImpl = vi.fn(async (input: Parameters<typeof fetch>[0]) => {
    const url = String(input)
    if (failNetwork) throw new Error('connection refused')
    if (url.endsWith('/health')) {
      if (!reachable) throw new Error('connection refused')
      return new Response(
        JSON.stringify({
          status: 'ok',
          components: [{ name: 'api', state: 'running' }],
          health: { degraded: 0, failed: 0, plugins_tracked: 0 },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    }
    if (url.endsWith('/version')) {
      if (!reachable) return new Response('offline', { status: 503 })
      return new Response(JSON.stringify({ core_version: version }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    return new Response('not found', { status: 404 })
  })
  vi.stubGlobal('fetch', fetchImpl)
  return fetchImpl
}

afterEach(() => {
  delete window.__TAURI_INTERNALS__
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('desktop host bar (13-02/13-04)', () => {
  it('shows Start when Core is not reachable and starts it through the host command', async () => {
    let running = false
    let reachable = false
    const invoke = installBridge({
      core_status: () => ({ running, pid: running ? 1234 : null }),
      start_core: () => {
        running = true
        reachable = true
        return { running, pid: 1234 }
      },
      client_info: () => ({
        appVersion: '0.1.0',
        coreMinVersion: '0.1.0',
        coreMaxVersionExclusive: '1.0.0',
      }),
    })
    stubHealthFetch({ reachable: false })
    // After start we need reachability to flip true.
    const fetchImpl = vi.fn(async (input: Parameters<typeof fetch>[0]) => {
      const url = String(input)
      if (url.endsWith('/health')) {
        if (!reachable) throw new Error('connection refused')
        return new Response(
          JSON.stringify({ status: 'ok', components: [{ name: 'api', state: 'running' }] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (url.endsWith('/version')) {
        return new Response(JSON.stringify({ core_version: '0.5.0' }), { status: 200 })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchImpl)

    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()

    expect(wrapper.text()).toContain('Core stopped')
    const start = wrapper.findAll('button').find((button) => button.text() === 'Start Orbit')
    expect(start).toBeDefined()
    await start?.trigger('click')
    await flushPromises()

    expect(invoke).toHaveBeenCalledWith('start_core', {})
    expect(wrapper.text()).toContain('Core running (managed by this app, pid 1234)')
    expect(wrapper.text()).not.toContain('Start Orbit')
    expect(wrapper.findAll('button').some((button) => button.text() === 'Stop')).toBe(true)
    expect(wrapper.emitted('core-started')).toBeTruthy()
    wrapper.unmount()
  })

  it('hides Start and Stop when a Core is reachable but not managed by this session', async () => {
    const invoke = installBridge({
      core_status: () => ({ running: false, pid: null }),
      client_info: () => ({
        appVersion: '0.1.0',
        coreMinVersion: '0.1.0',
        coreMaxVersionExclusive: '1.0.0',
      }),
    })
    stubHealthFetch({ reachable: true })

    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()

    expect(wrapper.text()).toContain('Core already running (external)')
    expect(wrapper.findAll('button').some((button) => button.text() === 'Start Orbit')).toBe(false)
    expect(wrapper.findAll('button').some((button) => button.text() === 'Stop')).toBe(false)
    expect(wrapper.text()).toContain('Started outside this app')
    expect(wrapper.text()).toContain('will not start or stop it')
    expect(invoke).not.toHaveBeenCalledWith('start_core', {})
    expect(invoke).not.toHaveBeenCalledWith('stop_core', {})
    wrapper.unmount()
  })

  it('treats probe failures as not reachable (no crash, Start visible)', async () => {
    installBridge({
      core_status: () => ({ running: false, pid: null }),
    })
    stubHealthFetch({ failNetwork: true })

    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()

    expect(wrapper.text()).toContain('Core stopped')
    expect(wrapper.findAll('button').some((button) => button.text() === 'Start Orbit')).toBe(true)
    expect(wrapper.text()).not.toContain('external')
    wrapper.unmount()
  })

  it('opens the diagnostics directories through the host commands', async () => {
    const invoke = installBridge({
      core_status: () => ({ running: false, pid: null }),
      open_orbit_home: () => null,
      open_logs: () => null,
      open_plugins: () => null,
    })
    stubHealthFetch({ reachable: false })
    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()

    for (const label of ['Orbit home', 'Logs', 'Plugins']) {
      const button = wrapper.findAll('button').find((candidate) => candidate.text() === label)
      await button?.trigger('click')
    }
    await flushPromises()

    expect(invoke).toHaveBeenCalledWith('open_orbit_home', {})
    expect(invoke).toHaveBeenCalledWith('open_logs', {})
    expect(invoke).toHaveBeenCalledWith('open_plugins', {})
    wrapper.unmount()
  })

  it('does not poll outside the desktop shell', async () => {
    stubHealthFetch({ reachable: false })
    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()
    expect(wrapper.text()).toContain('Core status unknown')
    wrapper.unmount()
  })
})
