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

/** Valid `orbit.view/2` descriptor exercising every new node (15-08 §6). */
export function descriptorV2Fixture(): Record<string, unknown> {
  return {
    format: 'orbit.view/2',
    view_id: VIEW_ID,
    revision: 1,
    locale: 'en',
    state: {
      trend: [1, 2, 3],
      status: 'partial',
      ready: true,
    },
    root: {
      id: 'main-panel',
      type: 'Panel',
      variant: 'standard',
      title: { key: 'view.main.title' },
      children: [
        {
          id: 'layout',
          type: 'Columns',
          columns: 2,
          children: [
            {
              id: 'sleep-chart',
              type: 'Chart',
              variant: 'line',
              series: [
                {
                  label: { key: 'chart.sleep' },
                  unit: 'h',
                  points: [
                    { kind: 'literal', value: 7.2 },
                    { kind: 'literal', value: 6.8 },
                  ],
                  state: 'partial',
                },
                {
                  label: { key: 'chart.trend' },
                  points: { source: 'state', path: 'trend' },
                },
              ],
              x_labels: [{ key: 'chart.mon' }, { key: 'chart.tue' }],
              threshold: 8,
              a11y: { name_key: 'chart.sleep.name', table_fallback: true },
            },
            {
              id: 'hrv-metric',
              type: 'Metric Card',
              label: { key: 'metric.hrv' },
              value: { kind: 'binding', binding: { source: 'state', path: 'trend[0]' } },
              unit: 'ms',
              delta: { value: { kind: 'literal', value: 2 }, direction: 'up' },
              sparkline: [
                { kind: 'literal', value: 1 },
                { kind: 'literal', value: 2 },
              ],
              status: 'partial',
              a11y: { name_key: 'metric.hrv.name' },
            },
          ],
        },
        {
          id: 'sections',
          type: 'Tabs',
          active: 'history',
          items: [
            {
              id: 'history',
              label: { key: 'tabs.history' },
              children: [
                { id: 'advice', type: 'Markdown', text: { key: 'markdown.advice' } },
              ],
            },
            {
              id: 'config',
              label: { key: 'tabs.config' },
              children: [
                {
                  id: 'settings-form',
                  type: 'Form Layout',
                  variant: 'one-column',
                  editable: true,
                  fields: [
                    {
                      key: 'prompt',
                      label: { key: 'form.prompt' },
                      control: 'textarea',
                      value: { kind: 'binding', binding: { source: 'state', path: 'trend' } },
                      required: true,
                      rows: 4,
                      help: { key: 'form.prompt.help' },
                    },
                    {
                      key: 'model',
                      label: { key: 'form.model' },
                      control: 'select',
                      value: { kind: 'literal', value: 'm1' },
                      options: [
                        { value: 'm1', label: { key: 'model.m1' } },
                        { value: 'm2', label: { key: 'model.m2' } },
                      ],
                    },
                    {
                      key: 'enabled',
                      label: { key: 'form.enabled' },
                      control: 'toggle',
                      value: { kind: 'literal', value: true },
                    },
                    {
                      key: 'checked',
                      label: { key: 'form.check' },
                      control: 'checkbox',
                      value: { kind: 'literal', value: false },
                    },
                    {
                      key: 'effort',
                      label: { key: 'form.effort' },
                      control: 'number',
                      value: { kind: 'literal', value: 3 },
                      error_key: 'error.field',
                    },
                  ],
                  submit: {
                    action: 'save-config',
                    confirm: {
                      title_key: 'confirm.title',
                      message_key: 'confirm.message',
                      confirm_key: 'confirm.confirm',
                    },
                  },
                },
              ],
            },
          ],
        },
      ],
    },
    actions: {
      'save-config': {
        kind: 'invoke',
        invocation_id: INVOCATION_ID,
        handler: 'save_config',
        args: { origin: { kind: 'literal', value: 'view' } },
      },
    },
    subscriptions: {
      'chart-updated': { event: 'core.chart.updated', nodes: ['sleep-chart'] },
    },
  }
}

export const CATALOG_V2_FIXTURE: Record<string, string> = {
  ...CATALOG_FIXTURE,
  'chart.sleep': 'Sleep',
  'chart.trend': 'Trend',
  'chart.mon': 'Monday',
  'chart.tue': 'Tuesday',
  'chart.sleep.name': 'Sleep duration',
  'metric.hrv': 'HRV',
  'metric.hrv.name': 'Heart rate variability',
  'tabs.history': 'History',
  'tabs.config': 'Configuration',
  'markdown.advice': '## Advice\n\nSleep was **steady** this week.',
  'form.prompt': 'Prompt',
  'form.prompt.help': 'What the agent should do',
  'form.model': 'Model',
  'model.m1': 'Model one',
  'model.m2': 'Model two',
  'form.enabled': 'Enabled',
  'form.check': 'Include history',
  'form.effort': 'Effort',
  'error.field': 'Effort is out of range',
  'confirm.title': 'Save the configuration?',
  'confirm.message': 'The values will be sent to the plugin.',
  'confirm.confirm': 'Save',
  'confirm.ok': 'Save',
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
