/**
 * Shared fixtures for the plugin-view tests (prompt 04-07).
 *
 * The descriptor mirrors the 03-06 §8.1 example: a `hello-world.main` view
 * with a refresh invoke action and the `view.main.*` i18n keys.
 */

export const VIEW_ID = 'hello-world.main'
export const PLUGIN_ID = 'hello-world'
export const INVOCATION_ID = 'a3bb189e-8bf9-4888-9912-ace4e6543002'

export function descriptorFixture(): Record<string, unknown> {
  return {
    format: 'orbit.view/1',
    view_id: VIEW_ID,
    revision: 1,
    locale: 'en',
    state: {
      greeting: 'Hello from Orbit!',
      activations: 3,
      status: 'running',
      ready: true,
      empty: false,
      loading: false,
      error: false,
    },
    root: {
      id: 'main-panel',
      type: 'Panel',
      variant: 'standard',
      title: { key: 'view.main.title' },
      children: [
        {
          id: 'greeting-text',
          type: 'Text',
          variant: 'body-md',
          text: { source: 'state', path: 'greeting' },
        },
        {
          id: 'count-badge',
          type: 'Badge',
          variant: 'state',
          state: 'running',
          text: {
            key: 'view.main.activations',
            params: {
              count: { kind: 'binding', binding: { source: 'state', path: 'activations' } },
            },
          },
        },
        {
          id: 'status',
          type: 'Status Indicator',
          variant: 'dot-label',
          state: 'running',
          label: { key: 'state.running' },
          a11y: { name_key: 'view.main.a11y.status' },
        },
        {
          id: 'refresh-button',
          type: 'Button',
          variant: 'secondary',
          label: { key: 'view.main.refresh' },
          icon: 'refresh-cw',
          action: 'refresh',
          a11y: { name_key: 'view.main.a11y.refresh' },
        },
        {
          id: 'greeting-kv',
          type: 'Key Value List',
          variant: 'two-column',
          rows: [
            {
              label: { key: 'view.main.greeting.label' },
              value: { kind: 'binding', binding: { source: 'state', path: 'greeting' } },
            },
          ],
        },
        {
          id: 'hidden-note',
          type: 'Text',
          variant: 'caption',
          text: { key: 'view.main.hidden' },
          when: { kind: 'literal', value: false },
        },
      ],
    },
    subscriptions: {
      'hello-state': { event: 'event.hello-world.started', nodes: ['greeting-text'] },
    },
    actions: {
      refresh: {
        kind: 'invoke',
        invocation_id: INVOCATION_ID,
        handler: 'refresh',
        on: {
          success: { refresh: ['greeting-text'] },
          failure: { error_key: 'error.refresh', refresh: ['greeting-text'] },
        },
      },
    },
  }
}

export const CATALOG_FIXTURE: Record<string, string> = {
  'view.main.title': 'Hello',
  'view.main.activations': '{count} activation',
  'view.main.activations.plural': '{count} activations',
  'state.running': 'Running',
  'view.main.a11y.status': 'Service status',
  'view.main.refresh': 'Refresh',
  'view.main.a11y.refresh': 'Refresh the greeting',
  'view.main.greeting.label': 'Greeting',
  'confirm.title': 'Refresh the greeting?',
  'confirm.message': 'The greeting will be recomputed.',
  'confirm.confirm': 'Refresh',
  'error.refresh': 'The refresh failed.',
}

export interface FakeDescriptorApi {
  getDescriptor: ReturnType<typeof vi.fn>
  getI18nCatalog: ReturnType<typeof vi.fn>
  invoke: ReturnType<typeof vi.fn>
}

import { vi } from 'vitest'

export function fakeApi(
  options: {
    descriptor?: Record<string, unknown>
    catalog?: Record<string, string>
    invokeError?: Error
    invokePayload?: unknown
  } = {},
): FakeDescriptorApi {
  const source = options.descriptor ?? descriptorFixture()
  return {
    getDescriptor: vi.fn(() => Promise.resolve(JSON.parse(JSON.stringify(source)))),
    getI18nCatalog: vi.fn(() =>
      Promise.resolve(
        options.catalog !== undefined ? { ...options.catalog } : { ...CATALOG_FIXTURE },
      ),
    ),
    invoke:
      options.invokeError !== undefined
        ? vi.fn(() => Promise.reject(options.invokeError))
        : vi.fn(() =>
            Promise.resolve({
              invocation_id: INVOCATION_ID,
              status: 'ok',
              ...(options.invokePayload !== undefined ? { payload: options.invokePayload } : {}),
            }),
          ),
  }
}

export function fakeEvents(): {
  subscribe: ReturnType<typeof vi.fn>
  emit: (type: string, payload?: Record<string, unknown>) => void
  detachCount: () => number
} {
  const handlers = new Set<
    (event: { seq: number; type: string; ts: string; payload: Record<string, unknown> }) => void
  >()
  let seq = 0
  let detaches = 0
  return {
    subscribe: vi.fn(
      (
        handler: (event: {
          seq: number
          type: string
          ts: string
          payload: Record<string, unknown>
        }) => void,
      ) => {
        handlers.add(handler)
        return () => {
          handlers.delete(handler)
          detaches += 1
        }
      },
    ),
    emit: (type: string, payload: Record<string, unknown> = {}) => {
      seq += 1
      for (const handler of handlers) handler({ seq, type, ts: '2026-12-02T12:00:00Z', payload })
    },
    detachCount: () => detaches,
  }
}

export function viewFixture(): {
  viewId: string
  pluginId: string
  pluginLabel: string
  label: string
  icon: string | null
  route: string
  section: string
  permission: string | null
  title: string | null
  description: string | null
  shortcuts: string[]
  uiVersion: string
} {
  return {
    viewId: VIEW_ID,
    pluginId: PLUGIN_ID,
    pluginLabel: 'Hello World',
    label: 'Main',
    icon: 'puzzle',
    route: '/plugins/hello-world/main',
    section: 'general',
    permission: null,
    title: 'Hello World — Main',
    description: null,
    shortcuts: [],
    uiVersion: '1.0',
  }
}
