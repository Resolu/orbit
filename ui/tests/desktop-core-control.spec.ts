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

afterEach(() => {
  delete window.__TAURI_INTERNALS__
  vi.restoreAllMocks()
})

describe('desktop host bar (13-02)', () => {
  it('shows the stopped Core and starts it through the host command', async () => {
    let running = false
    const invoke = installBridge({
      core_status: () => ({ running, pid: running ? 1234 : null }),
      start_core: () => {
        running = true
        return { running, pid: 1234 }
      },
      client_info: () => ({
        appVersion: '0.1.0',
        coreMinVersion: '0.1.0',
        coreMaxVersionExclusive: '1.0.0',
      }),
    })
    const fetchImpl = vi.fn(async () =>
      new Response(JSON.stringify({ core_version: '0.5.0' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchImpl)

    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()

    expect(wrapper.text()).toContain('Core stopped')
    const start = wrapper.findAll('button').find((button) => button.text() === 'Start Orbit')
    expect(start).toBeDefined()
    await start?.trigger('click')
    await flushPromises()

    expect(invoke).toHaveBeenCalledWith('start_core', {})
    expect(wrapper.text()).toContain('Core running (pid 1234)')
    expect(wrapper.emitted('core-started')).toBeTruthy()
    wrapper.unmount()
    vi.unstubAllGlobals()
  })

  it('opens the diagnostics directories through the host commands', async () => {
    const invoke = installBridge({
      core_status: () => ({ running: false, pid: null }),
      open_orbit_home: () => null,
      open_logs: () => null,
      open_plugins: () => null,
    })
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
    const wrapper = mount(DesktopCoreControl, { props: { pollIntervalMs: 60_000 } })
    await flushPromises()
    expect(wrapper.text()).toContain('Core status unknown')
    wrapper.unmount()
  })
})
