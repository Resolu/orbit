/**
 * Prompt 15-05 — service methods of the bridge, tested through the real
 * dispatch table (validation, permissions, side effects and cleanup).
 */
import { describe, expect, it, vi } from 'vitest'

import { translate } from '@/i18n'
import { CoreApiError } from '@/services/core-api'
import {
  BRIDGE_SERVICE_LIMITS,
  boundEventData,
  createBridgeMethodTable,
  isValidPluginApiPath,
  parseEventPattern,
  type BridgeEvent,
  type BridgeMethodDependencies,
  type BridgeMethodTable,
} from '@/services/web-bridge-methods'
import type { PluginView } from '@/types/navigation'

function view(partial: Partial<PluginView> & Pick<PluginView, 'viewId' | 'pluginId'>): PluginView {
  return {
    pluginLabel: partial.pluginId,
    label: partial.viewId,
    icon: null,
    route: `/plugins/${partial.pluginId}/${partial.viewId.split('.').slice(1).join('.')}`,
    section: 'general',
    permission: null,
    title: null,
    description: null,
    shortcuts: [],
    uiVersion: '1.1.0',
    renderer: 'web',
    ...partial,
  }
}

const OWN = view({ viewId: 'demo.main', pluginId: 'demo' })
const GUARDED = view({
  viewId: 'demo.admin',
  pluginId: 'demo',
  permission: 'plugin:demo:admin',
})
const OTHER = view({ viewId: 'other.main', pluginId: 'other' })

const INVOCATION_ID = '01234567-89ab-4cde-8f01-23456789abcd'
const REVISION = 'a'.repeat(64)

interface DepsOptions {
  clock?: () => number
  listeners?: ((event: BridgeEvent) => void)[]
}

function createDeps(
  overrides: Partial<BridgeMethodDependencies> = {},
  options: DepsOptions = {},
): BridgeMethodDependencies & { listeners: ((event: BridgeEvent) => void)[] } {
  const listeners = options.listeners ?? []
  return {
    pluginId: 'demo',
    viewId: 'demo.main',
    sessionId: 'ws_1',
    views: () => [OWN, GUARDED, OTHER],
    pluginState: () => 'active',
    navigate: vi.fn(),
    checkPermission: vi.fn(async () => true),
    showToast: vi.fn(() => 1),
    pushNotification: vi.fn(async () => ({ notification_id: 'n1' })),
    confirm: vi.fn(async () => true),
    subscribeEvents: vi.fn((listener: (event: BridgeEvent) => void) => {
      listeners.push(listener)
      return () => {
        const index = listeners.indexOf(listener)
        if (index >= 0) listeners.splice(index, 1)
      }
    }),
    sendNotice: vi.fn(),
    writeClipboard: vi.fn(async () => true),
    configApi: {
      get: vi.fn(async () => ({ config: { a: 1 }, revision: REVISION })),
      save: vi.fn(async () => ({ saved: true as const, revision: REVISION, config: { a: 2 } })),
    },
    actionInvoker: vi.fn(async () => ({ status: 'completed', payload: { ok: true } })),
    apiClient: vi.fn(async () => ({
      status: 200,
      headers: { 'content-type': 'application/json' },
      body: { ok: true },
      truncated: false,
    })),
    now: options.clock ?? (() => 0),
    idFactory: () => INVOCATION_ID,
    ...overrides,
    listeners,
  } as BridgeMethodDependencies & { listeners: ((event: BridgeEvent) => void)[] }
}

function table(deps: BridgeMethodDependencies = createDeps()): BridgeMethodTable {
  return createBridgeMethodTable(deps)
}

async function call(
  dispatch: BridgeMethodTable,
  method: string,
  params: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const entry = dispatch.entries[method]
  if (entry === undefined || typeof entry === 'function') {
    throw new Error(`no handler for ${method}`)
  }
  return await entry.handle(params)
}

describe('parameter validation (BRIDGE-003, BRIDGE_INVALID_PARAMS)', () => {
  const cases: [string, Record<string, unknown>][] = [
    ['navigate', {}],
    ['navigate', { view_id: 42 }],
    ['navigate', { view_id: `demo.${'x'.repeat(190)}` }],
    ['navigate', { view_id: 'demo.main', extra: true }],
    ['notify.toast', {}],
    ['notify.toast', { level: 'nope', message: 'x' }],
    ['notify.toast', { level: 'info', message: '' }],
    ['notify.toast', { level: 'info', message: 'x'.repeat(513) }],
    ['notify.toast', { level: 'info', message: 'x', duration_ms: 10 }],
    ['notify.toast', { level: 'info', message: 'x', source: 'plugin:evil' }],
    ['notify.push', {}],
    ['notify.push', { title: '' }],
    ['notify.push', { title: 'x', body: 'y'.repeat(2_049) }],
    ['notify.push', { title: 'x', source: 'plugin:evil' }],
    ['dialog.confirm', {}],
    ['dialog.confirm', { title: 't', message: 'm' }],
    ['dialog.confirm', { title: 'x'.repeat(121), message: 'm', confirm_label: 'ok' }],
    ['events.subscribe', {}],
    ['events.subscribe', { pattern: 'event.other.*' }],
    ['events.subscribe', { pattern: 'event.demo.*', extra: 1 }],
    ['events.unsubscribe', {}],
    ['events.unsubscribe', { subscription_id: '' }],
    ['action.invoke', {}],
    ['action.invoke', { action: '' }],
    ['action.invoke', { action: 'x'.repeat(65) }],
    ['action.invoke', { action: 'run', args: 'nope' }],
    ['api.request', {}],
    ['api.request', { method: 'HEAD', path: '/x' }],
    ['api.request', { method: 'GET', path: 'x' }],
    ['api.request', { method: 'GET', path: '/../core' }],
    ['api.request', { method: 'GET', path: '/a//b' }],
    ['api.request', { method: 'GET', path: '/x', headers: { cookie: 'a' } }],
    ['config.get', { keys: 'x' }],
    ['config.get', { keys: ['a.b.c.d.e.f.g.h.i'] }],
    ['config.save', {}],
    ['config.save', { patch: { a: 1 } }],
    ['config.save', { patch: { a: 1 }, if_revision: 'x' }],
    ['clipboard.write', {}],
    ['clipboard.write', { text: '' }],
    ['clipboard.write', { text: 'x'.repeat(BRIDGE_SERVICE_LIMITS.maxClipboardLength + 1) }],
  ]

  it.each(cases)('refuses %s with %o', async (method, params) => {
    const deps = createDeps()
    const dispatch = table(deps)
    await expect(call(dispatch, method, params)).rejects.toMatchObject({
      code: 'BRIDGE_INVALID_PARAMS',
    })
    // Validation happens before any side effect.
    expect(deps.navigate).not.toHaveBeenCalled()
    expect(deps.showToast).not.toHaveBeenCalled()
    expect(deps.pushNotification).not.toHaveBeenCalled()
    expect(deps.confirm).not.toHaveBeenCalled()
    expect(deps.actionInvoker).not.toHaveBeenCalled()
    expect(deps.apiClient).not.toHaveBeenCalled()
    expect(deps.writeClipboard).not.toHaveBeenCalled()
  })
})

describe('navigate (CUI-317)', () => {
  it('navigates to an own registered view with a bounded query', async () => {
    const deps = createDeps()
    const result = await call(table(deps), 'navigate', {
      view_id: 'demo.main',
      query: { tab: 'two' },
    })
    expect(result).toEqual({ navigated: true })
    expect(deps.navigate).toHaveBeenCalledWith('/plugins/demo/main?tab=two')
  })

  it('accepts the exact route alias of a registered view', async () => {
    const deps = createDeps()
    await call(table(deps), 'navigate', { view_id: '/plugins/demo/admin' })
    expect(deps.navigate).toHaveBeenCalledWith('/plugins/demo/admin')
  })

  it('refuses a javascript: or external reference', async () => {
    const deps = createDeps()
    for (const viewId of ['javascript:alert(1)', 'https://evil.example/']) {
      await expect(call(table(deps), 'navigate', { view_id: viewId })).rejects.toMatchObject({
        code: 'BRIDGE_INVALID_PARAMS',
      })
    }
    // A protocol-relative path is well-formed but is not a registered view.
    await expect(
      call(table(deps), 'navigate', { view_id: '//evil.example/x' }),
    ).rejects.toMatchObject({ code: 'NOT_FOUND' })
    expect(deps.navigate).not.toHaveBeenCalled()
  })

  it('refuses a view of another plugin or an unknown view', async () => {
    const deps = createDeps()
    for (const viewId of ['other.main', 'demo.missing']) {
      await expect(call(table(deps), 'navigate', { view_id: viewId })).rejects.toMatchObject({
        code: 'NOT_FOUND',
      })
    }
    expect(deps.navigate).not.toHaveBeenCalled()
  })

  it('refuses a view of a disabled plugin', async () => {
    const deps = createDeps({ pluginState: () => 'disabled' })
    await expect(
      call(table(deps), 'navigate', { view_id: 'demo.main' }),
    ).rejects.toMatchObject({ code: 'NOT_FOUND' })
    expect(deps.navigate).not.toHaveBeenCalled()
  })

  it('refuses when the target view permission is denied', async () => {
    const deps = createDeps({ checkPermission: vi.fn(async () => false) })
    await expect(
      call(table(deps), 'navigate', { view_id: 'demo.admin' }),
    ).rejects.toMatchObject({ code: 'PERMISSION_DENIED' })
    expect(deps.checkPermission).toHaveBeenCalledWith('user', 'plugin:demo:admin')
    expect(deps.navigate).not.toHaveBeenCalled()
  })
})

describe('notifications (CUI-1301)', () => {
  it('shows a toast through the Host queue', async () => {
    const deps = createDeps()
    const result = await call(table(deps), 'notify.toast', {
      level: 'warning',
      message: 'careful',
      duration_ms: 3_000,
    })
    expect(result).toEqual({ shown: true })
    expect(deps.showToast).toHaveBeenCalledWith({
      level: 'warning',
      message: 'careful',
      durationMs: 3_000,
    })
  })

  it('rate-limits toasts after the burst of the window', async () => {
    let clock = 0
    const deps = createDeps({}, { clock: () => clock })
    const dispatch = table(deps)
    for (let index = 0; index < BRIDGE_SERVICE_LIMITS.maxToastPerWindow; index += 1) {
      await call(dispatch, 'notify.toast', { level: 'info', message: `m${index}` })
    }
    await expect(
      call(dispatch, 'notify.toast', { level: 'info', message: 'too many' }),
    ).rejects.toMatchObject({ code: 'RATE_LIMITED' })
    // A new window allows again.
    clock = BRIDGE_SERVICE_LIMITS.toastWindowMs
    await expect(
      call(dispatch, 'notify.toast', { level: 'info', message: 'again' }),
    ).resolves.toEqual({ shown: true })
  })

  it('pushes an informative notification with the plugin source injected', async () => {
    const deps = createDeps()
    const result = await call(table(deps), 'notify.push', {
      title: 'Build done',
      body: 'All green',
      level: 'success',
      category: 'informative',
    })
    expect(result).toEqual({ notification_id: 'n1' })
    expect(deps.pushNotification).toHaveBeenCalledWith({
      pluginId: 'demo',
      title: 'Build done',
      body: 'All green',
      level: 'success',
      category: 'informative',
    })
  })

  it('fails closed when the notification service is unavailable', async () => {
    const deps = createDeps()
    delete deps.pushNotification
    await expect(
      call(table(deps), 'notify.push', { title: 'x' }),
    ).rejects.toMatchObject({ code: 'CAPABILITY_UNAVAILABLE' })
  })
})

describe('dialog.confirm', () => {
  it('returns the Host decision', async () => {
    const deps = createDeps({ confirm: vi.fn(async () => true) })
    const result = await call(table(deps), 'dialog.confirm', {
      title: 'Delete',
      message: 'Really?',
      confirm_label: 'Delete',
      cancel_label: 'Keep',
      danger: true,
    })
    expect(result).toEqual({ confirmed: true })
    expect(deps.confirm).toHaveBeenCalledWith({
      title: 'Delete',
      message: 'Really?',
      confirmLabel: 'Delete',
      cancelLabel: 'Keep',
      danger: true,
    })
  })

  it('resolves every pending dialog with false on dispose', async () => {
    let resolveDialog: ((value: boolean) => void) | null = null
    const deps = createDeps({
      confirm: () =>
        new Promise<boolean>((resolve) => {
          resolveDialog = resolve
        }),
    })
    const dispatch = table(deps)
    const pending = call(dispatch, 'dialog.confirm', {
      title: 't',
      message: 'm',
      confirm_label: 'ok',
    })
    await Promise.resolve()
    expect(resolveDialog).not.toBeNull()
    dispatch.dispose()
    await expect(pending).resolves.toEqual({ confirmed: false })
  })
})

describe('events (own namespace only)', () => {
  it('accepts only the plugin namespace pattern', () => {
    expect(parseEventPattern('event.demo.*', 'demo')).toBe('event.demo.')
    expect(parseEventPattern('plugin.demo.run.*', 'demo')).toBe('plugin.demo.run.')
    for (const pattern of [
      'event.other.*',
      'event.demo',
      'event.demo.run',
      'event.demo.*.*',
      'ui.*',
      '*',
    ]) {
      expect(parseEventPattern(pattern, 'demo')).toBeNull()
    }
    // A plugin id is a literal, never a regex.
    expect(parseEventPattern('event.d.mo.*', 'd.mo')).not.toBeNull()
    expect(parseEventPattern('event.dXmo.*', 'd.mo')).toBeNull()
  })

  it('delivers only matching, redacted and bounded events, then stops', async () => {
    const listeners: ((event: BridgeEvent) => void)[] = []
    const deps = createDeps({}, { listeners })
    const dispatch = table(deps)
    const subscription = await call(dispatch, 'events.subscribe', { pattern: 'event.demo.*' })
    expect(subscription).toEqual({ subscription_id: 'sub_1' })
    const listener = listeners[0]
    expect(listener).toBeDefined()

    listener?.({
      type: 'event.demo.run.completed',
      payload: { token: 'secret', nested: { password: 'p' }, ok: 1 },
    })
    listener?.({ type: 'event.other.run.completed', payload: { ok: 2 } })
    expect(deps.sendNotice).toHaveBeenCalledTimes(1)
    expect(deps.sendNotice).toHaveBeenCalledWith('event', {
      subscription_id: 'sub_1',
      type: 'event.demo.run.completed',
      data: { token: '[redacted]', nested: { password: '[redacted]' }, ok: 1 },
    })

    await call(dispatch, 'events.unsubscribe', { subscription_id: 'sub_1' })
    listener?.({ type: 'event.demo.run.completed', payload: {} })
    expect(deps.sendNotice).toHaveBeenCalledTimes(1)
    await expect(
      call(dispatch, 'events.unsubscribe', { subscription_id: 'sub_1' }),
    ).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })

  it('marks an oversized event payload as truncated', () => {
    const bounded = boundEventData({
      items: Array.from({ length: 256 }, () => 'x'.repeat(4_096)),
    })
    expect(bounded).toEqual({ truncated: true })
  })

  it('quota: eight subscriptions then RATE_LIMITED', async () => {
    const deps = createDeps()
    const dispatch = table(deps)
    for (let index = 0; index < BRIDGE_SERVICE_LIMITS.maxSubscriptions; index += 1) {
      await call(dispatch, 'events.subscribe', { pattern: 'event.demo.*' })
    }
    await expect(
      call(dispatch, 'events.subscribe', { pattern: 'event.demo.*' }),
    ).rejects.toMatchObject({ code: 'RATE_LIMITED' })
  })

  it('dispose unsubscribes from the Host event stream', async () => {
    const listeners: ((event: BridgeEvent) => void)[] = []
    const deps = createDeps({}, { listeners })
    const dispatch = table(deps)
    await call(dispatch, 'events.subscribe', { pattern: 'event.demo.*' })
    expect(listeners).toHaveLength(1)
    dispatch.dispose()
    expect(listeners).toHaveLength(0)
  })
})

describe('action.invoke (seam on the existing /ui/invoke route)', () => {
  it('forwards a bounded request with a Host-generated invocation id', async () => {
    const deps = createDeps()
    const result = await call(table(deps), 'action.invoke', {
      action: 'run-analysis',
      args: { depth: 2 },
    })
    expect(result).toEqual({ status: 'ok', payload: { ok: true } })
    expect(deps.actionInvoker).toHaveBeenCalledWith({
      pluginId: 'demo',
      viewId: 'demo.main',
      action: 'run-analysis',
      invocationId: INVOCATION_ID,
      args: { depth: 2 },
    })
  })

  it('maps a Core refusal without leaking its message', async () => {
    const deps = createDeps({
      actionInvoker: vi.fn(async () => {
        throw new CoreApiError({
          code: 'CAPABILITY_UNAVAILABLE',
          message: '/srv/secret/path failed',
        })
      }),
    })
    const error = await call(table(deps), 'action.invoke', { action: 'run' }).catch(
      (caught: unknown) => caught,
    )
    expect(error).toMatchObject({ code: 'CAPABILITY_UNAVAILABLE' })
    expect(String(error)).not.toContain('/srv/secret')
  })

  it('generates a distinct invocation id per call', async () => {
    let sequence = 0
    const deps = createDeps({
      idFactory: () => `${String(sequence++).padStart(8, '0')}-0000-4000-8000-000000000000`,
    })
    const dispatch = table(deps)
    await call(dispatch, 'action.invoke', { action: 'a' })
    await call(dispatch, 'action.invoke', { action: 'a' })
    const calls = (deps.actionInvoker as ReturnType<typeof vi.fn>).mock.calls as [
      { invocationId: string },
    ][]
    expect(calls[0]?.[0].invocationId).not.toBe(calls[1]?.[0].invocationId)
  })
})

describe('api.request (plugin namespace only)', () => {
  it('validates the relative path grammar', () => {
    for (const path of ['/', '/v1/items', '/v1/items/']) expect(isValidPluginApiPath(path)).toBe(true)
    for (const path of [
      '',
      'v1/items',
      '/../core/plugins',
      '/a//b',
      '/a/./b',
      '/%2e%2e/x',
      'https://evil.example/',
      '/a\\b',
      `/${'x'.repeat(513)}`,
    ]) {
      expect(isValidPluginApiPath(path)).toBe(false)
    }
  })

  it('executes a valid request through the injected client', async () => {
    const deps = createDeps()
    const result = await call(table(deps), 'api.request', {
      method: 'POST',
      path: '/v1/items',
      query: { page: '2' },
      headers: { accept: 'application/json' },
      body: { name: 'x' },
    })
    expect(result).toMatchObject({ status: 200, truncated: false })
    expect(deps.apiClient).toHaveBeenCalledWith({
      method: 'POST',
      path: '/v1/items',
      query: { page: '2' },
      headers: { accept: 'application/json' },
      body: { name: 'x' },
    })
  })
})

describe('config (15-10 seam)', () => {
  it('reads and saves through the configuration service', async () => {
    const deps = createDeps()
    const dispatch = table(deps)
    await expect(call(dispatch, 'config.get', { keys: ['a'] })).resolves.toEqual({
      config: { a: 1 },
      revision: REVISION,
    })
    await expect(
      call(dispatch, 'config.save', { patch: { a: 2 }, if_revision: REVISION }),
    ).resolves.toEqual({ saved: true, revision: REVISION, config: { a: 2 } })
  })

  it('is available through the configuration service of 15-10', async () => {
    const deps = createDeps()
    const dispatch = table(deps)
    await expect(call(dispatch, 'config.get', {})).resolves.toEqual({
      config: { a: 1 },
      revision: REVISION,
    })
    expect(deps.configApi?.get).toHaveBeenCalledWith('demo', undefined)
    await expect(
      call(dispatch, 'config.save', { patch: { a: 2 }, if_revision: REVISION }),
    ).resolves.toEqual({ saved: true, revision: REVISION, config: { a: 2 } })
    // The explicit service grant is consulted on every write, never cached.
    expect(deps.checkPermission).toHaveBeenCalledWith('plugin:demo', 'config:write:demo')
  })

  it('fails closed when the Host has no configuration service', async () => {
    const deps = createDeps({ configApi: null })
    const dispatch = table(deps)
    await expect(call(dispatch, 'config.get', {})).rejects.toMatchObject({
      code: 'CAPABILITY_UNAVAILABLE',
    })
    await expect(
      call(dispatch, 'config.save', { patch: { a: 1 }, if_revision: REVISION }),
    ).rejects.toMatchObject({ code: 'CAPABILITY_UNAVAILABLE' })
  })

  it('refuses config.save without the explicit write grant', async () => {
    const deps = createDeps({ checkPermission: vi.fn(async () => false) })
    await expect(
      call(table(deps), 'config.save', { patch: { a: 1 }, if_revision: REVISION }),
    ).rejects.toMatchObject({ code: 'PERMISSION_DENIED' })
    expect(deps.configApi?.save).not.toHaveBeenCalled()
  })
})

describe('clipboard.write', () => {
  it('writes, confirms visually and refuses an unavailable clipboard', async () => {
    const deps = createDeps()
    await expect(call(table(deps), 'clipboard.write', { text: 'hello' })).resolves.toEqual({
      written: true,
    })
    expect(deps.writeClipboard).toHaveBeenCalledWith('hello')
    expect(deps.showToast).toHaveBeenCalledWith({
      level: 'success',
      message: translate('bridge.clipboard.copied'),
    })

    const refused = createDeps({ writeClipboard: vi.fn(async () => false) })
    await expect(
      call(table(refused), 'clipboard.write', { text: 'hello' }),
    ).rejects.toMatchObject({
      code: 'PERMISSION_DENIED',
      details: { reason: 'user-activation-required' },
    })
  })
})
