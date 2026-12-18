import { afterEach, describe, expect, it, vi } from 'vitest'

import { configureCoreRuntime, coreApiBase, coreToken, resetCoreRuntime } from '@/services/api-base'
import {
  checkCoreCompatibility,
  DesktopHostError,
  desktopBootstrap,
  evaluateCompatibility,
  invokeHost,
  isDesktopHost,
} from '@/services/desktop-host'

function installBridge(handlers: Record<string, (args?: Record<string, unknown>) => unknown>) {
  window.__TAURI_INTERNALS__ = {
    invoke: vi.fn(async (command: string, args?: Record<string, unknown>) => {
      const handler = handlers[command]
      if (handler === undefined) throw new Error(`unexpected host command: ${command}`)
      return handler(args)
    }) as unknown as <T>(command: string, args?: Record<string, unknown>) => Promise<T>,
  }
}

afterEach(() => {
  delete window.__TAURI_INTERNALS__
  resetCoreRuntime()
  vi.restoreAllMocks()
})

describe('desktop host bridge (13-02)', () => {
  it('reports the browser mode when no Tauri bridge exists', () => {
    expect(isDesktopHost()).toBe(false)
  })

  it('detects the Tauri bridge and invokes typed host commands', async () => {
    installBridge({ core_status: () => ({ running: true, pid: 42 }) })
    expect(isDesktopHost()).toBe(true)
    expect(await invokeHost('core_status')).toEqual({ running: true, pid: 42 })
  })

  it('rejects host commands outside the desktop shell', async () => {
    await expect(invokeHost('core_status')).rejects.toBeInstanceOf(DesktopHostError)
  })

  it('bootstraps the runtime endpoint and token from the shell configuration', async () => {
    installBridge({
      core_connection: () => ({
        apiBase: 'http://127.0.0.1:8421/api/core',
        eventsUrl: 'http://127.0.0.1:8421/api/core/events',
        host: '127.0.0.1',
        port: 8421,
        token: 'secret',
        home: '/home/user/.orbit',
      }),
    })

    const runtime = await desktopBootstrap()
    expect(runtime).toEqual({ apiBase: 'http://127.0.0.1:8421/api/core', token: 'secret' })

    if (runtime !== null) configureCoreRuntime(runtime)
    expect(coreApiBase()).toBe('http://127.0.0.1:8421/api/core')
    expect(coreToken()).toBe('secret')
  })

  it('stays offline (null) when the shell cannot read the configuration', async () => {
    installBridge({
      core_connection: () => {
        throw new Error('unreadable configuration')
      },
    })
    expect(await desktopBootstrap()).toBeNull()
  })

  it('classifies a Core version against the supported range', () => {
    const info = { coreMinVersion: '0.1.0', coreMaxVersionExclusive: '1.0.0' }
    expect(evaluateCompatibility('0.5.0', info)).toBe('compatible')
    expect(evaluateCompatibility('0.0.1', info)).toBe('too-old')
    expect(evaluateCompatibility('1.2.0', info)).toBe('too-new')
    expect(evaluateCompatibility(null, info)).toBe('unknown')
    expect(evaluateCompatibility('0.5.0', null)).toBe('unknown')
  })

  it('reads the Core version through the common API and reports compatibility', async () => {
    installBridge({
      client_info: () => ({
        appVersion: '0.1.0',
        coreMinVersion: '0.1.0',
        coreMaxVersionExclusive: '1.0.0',
      }),
    })
    configureCoreRuntime({ apiBase: 'http://127.0.0.1:8420/api/core', token: 'tok' })
    const fetchImpl = vi.fn(async (...args: Parameters<typeof fetch>) => {
      const [input, init] = args
      expect(String(input)).toBe('http://127.0.0.1:8420/api/core/version')
      expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer tok')
      return new Response(JSON.stringify({ core_version: '0.4.2' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }) as unknown as typeof fetch

    const report = await checkCoreCompatibility(fetchImpl)
    expect(report.coreVersion).toBe('0.4.2')
    expect(report.verdict).toBe('compatible')
    expect(report.minVersion).toBe('0.1.0')
    expect(report.maxVersionExclusive).toBe('1.0.0')
  })

  it('never throws when the Core is unreachable', async () => {
    installBridge({
      client_info: () => ({
        appVersion: '0.1.0',
        coreMinVersion: '0.1.0',
        coreMaxVersionExclusive: '1.0.0',
      }),
    })
    const fetchImpl = vi.fn(async () => {
      throw new Error('connection refused')
    }) as unknown as typeof fetch
    const report = await checkCoreCompatibility(fetchImpl)
    expect(report.coreVersion).toBeNull()
    expect(report.verdict).toBe('unknown')
  })
})
