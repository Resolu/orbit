/**
 * Prompt 10-02 — `/monitoring` page tests (UI 11, CUI-1101..1104).
 *
 * Covered: metric cards with « — » + explicit tooltip for non-measurable
 * values (MON-005), incident table and structured detail (never a raw
 * stack), severity/plugin/period/search filters, targeted real-time updates
 * (only the new row animates), stale-on-WebSocket-loss (data never erased),
 * per-zone API errors with Retry, unreachable plugin tooltip (EMPTY-007),
 * confirmed re-activation through the admin API (CUI-1102) and a11y
 * contracts (aria-live, aria-expanded).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'

import MonitoringPage from '@/components/monitoring/MonitoringPage.vue'
import MonitoringViewHeader from '@/components/monitoring/MonitoringViewHeader.vue'
import SystemStatus from '@/components/SystemStatus.vue'
import { pluginHealthState, structuredCause } from '@/services/monitoring'
import type { MonitoringApi } from '@/composables/useMonitoring'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { MonitoringEventsConnection } from '@/services/monitoring-events'
import type {
  GlobalHealthReport,
  HealthIncident,
  HealthIncidentList,
  PluginHealthOverview,
  PluginHealthOverviewList,
  UiEventEnvelope,
} from '@/types/core-api'

const NOW = Date.parse('2026-12-12T12:00:00Z')
const NOW_ISO = '2026-12-12T12:00:00+00:00'

function healthReport(overrides: Partial<GlobalHealthReport> = {}): GlobalHealthReport {
  return {
    status: 'running',
    components: [{ name: 'http-server', state: 'running' }],
    plugins_by_state: { active: 2, disabled: 1 },
    plugin_total: 3,
    uptime_seconds: 120,
    timestamp: NOW_ISO,
    health: {
      plugins_tracked: 3,
      healthy: 1,
      degraded: 1,
      failed: 1,
      incidents_total: 4,
      limits: {
        mode: 'in-process',
        best_effort: true,
        notes: [],
        subprocess_recommended: true,
      },
    },
    ...overrides,
  }
}

function incident(overrides: Partial<HealthIncident> = {}): HealthIncident {
  return {
    incident_id: 'inc_1',
    timestamp: '2026-12-12T11:58:00+00:00',
    plugin_id: 'heavy-ml',
    kind: 'handler_timeout',
    severity: 'failure',
    cause: 'The handler of plugin heavy-ml timed out',
    details: { timeout: true, error_type: 'TimeoutError' },
    invocation_id: 'inv-1',
    action: 'restart',
    result: 'restart scheduled in 2.0s',
    consecutive_failures: 2,
    ...overrides,
  }
}

function incidentList(items: HealthIncident[], total = items.length): HealthIncidentList {
  return {
    items,
    total,
    limits: {
      mode: 'in-process',
      best_effort: true,
      notes: [],
      subprocess_recommended: true,
    },
  }
}

function overview(overrides: Partial<PluginHealthOverview> = {}): PluginHealthOverview {
  return {
    plugin_id: 'heavy-ml',
    state: 'active',
    status: 'failed',
    cause: 'handler timeout',
    consecutive_failures: 2,
    restart_attempts: 1,
    policy: {
      heartbeat_interval: 10,
      check_interval: 30,
      miss_tolerance: 3,
      on_degraded: 'alert',
      on_failure: 'restart',
      restart_backoff: 2,
      restart_backoff_max: 60,
      max_consecutive_failures: 5,
      configured: false,
    },
    last_transition: '2026-12-12T11:57:00+00:00',
    last_incident_at: '2026-12-12T11:58:00+00:00',
    error: null,
    ...overrides,
  }
}

function overviewList(items: PluginHealthOverview[]): PluginHealthOverviewList {
  return { items, limits: null }
}

class FakeEvents implements MonitoringEventsConnection {
  handlers = new Set<(event: UiEventEnvelope) => void>()
  stateHandlers = new Set<(state: CoreEventsConnectionState) => void>()
  resumeHandlers = new Set<() => void>()

  subscribe(handler: (event: UiEventEnvelope) => void): () => void {
    this.handlers.add(handler)
    return () => this.handlers.delete(handler)
  }

  onStateChange(handler: (state: CoreEventsConnectionState) => void): () => void {
    this.stateHandlers.add(handler)
    return () => this.stateHandlers.delete(handler)
  }

  onResumeNeeded(handler: () => void): void {
    this.resumeHandlers.add(handler)
  }

  emit(type: string, payload: Record<string, unknown> = {}, seq = 1): void {
    for (const handler of this.handlers) {
      handler({ seq, type, ts: NOW_ISO, payload })
    }
  }

  emitState(state: CoreEventsConnectionState): void {
    for (const handler of this.stateHandlers) handler(state)
  }

  resume(): void {
    for (const handler of this.resumeHandlers) handler()
  }
}

interface MountOptions {
  incidents?: HealthIncident[]
  plugins?: PluginHealthOverview[]
  health?: GlobalHealthReport
  events?: FakeEvents
  incidentsFail?: boolean
  pluginsFail?: boolean
  healthFail?: boolean
}

async function mountMonitoring(options: MountOptions = {}) {
  const incidents = [...(options.incidents ?? [incident()])]
  const plugins = [...(options.plugins ?? [overview()])]
  const api = {
    getHealth: vi.fn(() =>
      options.healthFail === true
        ? Promise.reject(new Error('health down'))
        : Promise.resolve(options.health ?? healthReport()),
    ),
    listHealthIncidents: vi.fn(() =>
      options.incidentsFail === true
        ? Promise.reject(new Error('incidents down'))
        : Promise.resolve(incidentList([...incidents])),
    ),
    listHealthPlugins: vi.fn(() =>
      options.pluginsFail === true
        ? Promise.reject(new Error('plugins down'))
        : Promise.resolve(overviewList([...plugins])),
    ),
    activate: vi.fn(() =>
      Promise.resolve({
        operation_id: 'op-1',
        plugin_id: 'heavy-ml',
        operation: 'activate',
        status: 'accepted',
        detail: null,
      }),
    ),
  } satisfies MonitoringApi
  const wrapper = mount(MonitoringPage, {
    props: {
      api,
      ...(options.events !== undefined ? { events: options.events } : {}),
    },
  })
  await flushPromises()
  return { wrapper, api, incidents, plugins }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(NOW))
})

afterEach(() => {
  vi.useRealTimers()
})

describe('monitoring — layout and metric cards (UI 11 §2, DASH-002, MON-005)', () => {
  it('renders six cards and « — » + explicit tooltip for non-measurable metrics', async () => {
    const { wrapper } = await mountMonitoring()
    const cards = wrapper.findAll('[data-metric]')
    expect(cards).toHaveLength(6)

    for (const id of ['latencyP95', 'mcpErrors']) {
      const card = wrapper.find(`[data-metric="${id}"]`)
      expect(card.attributes('data-missing')).toBe('true')
      // Never 0, never empty: the dash and the documented reason.
      expect(card.text()).toContain('—')
      expect(card.text()).toContain('Not measurable in in-process mode')
      expect(card.text()).not.toMatch(/\b0\b/)
    }

    expect(wrapper.find('[data-metric="pluginsError"]').text()).toContain('1')
    expect(wrapper.find('[data-metric="overall"]').text()).toContain('1/3')
  })

  it('every card navigates to its management page (CUI-104)', async () => {
    const { wrapper } = await mountMonitoring()
    await wrapper.find('[data-metric="pluginsError"]').trigger('click')
    expect(window.location.pathname).toBe('/plugins')
    await wrapper.find('[data-metric="latencyP95"]').trigger('click')
    expect(window.location.pathname).toBe('/api')
  })
})

describe('monitoring — incident table and detail (CUI-1101)', () => {
  it('lists newest first with relative time, source link and type badge', async () => {
    const { wrapper } = await mountMonitoring({
      incidents: [
        incident({ incident_id: 'inc_old', timestamp: '2026-12-12T10:00:00+00:00' }),
        incident({ incident_id: 'inc_new', timestamp: '2026-12-12T11:59:00+00:00' }),
      ],
    })
    const rows = wrapper.findAll('[data-incident-id]')
    expect(rows[0]!.attributes('data-incident-id')).toBe('inc_new')
    expect(rows[0]!.text()).toContain('1m ago')
    expect(rows[0]!.text()).toContain('heavy-ml')
    expect(rows[0]!.text()).toContain('Handler timeout')
  })

  it('expands the structured detail, never a raw stack (ERR-003)', async () => {
    const { wrapper } = await mountMonitoring({
      incidents: [
        incident({
          cause:
            'The handler raised ValueError: bad input\nTraceback (most recent call last):\n  File "/home/secret/plugin.py", line 3',
        }),
      ],
    })
    const toggle = wrapper.find('[data-incident-id] button[aria-expanded]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')

    const detail = wrapper.find('[data-incident-detail]')
    expect(detail.exists()).toBe(true)
    expect(detail.text()).toContain('ValueError: bad input')
    expect(detail.text()).not.toContain('Traceback')
    expect(detail.text()).not.toContain('/home/secret')
    expect(detail.text()).toContain('inv-1')
    expect(detail.text()).toContain('Error type')
  })

  it('an auto-disabled incident exposes Re-activate and Adjust health policy (CUI-1102)', async () => {
    const { wrapper, api } = await mountMonitoring({
      incidents: [incident({ action: 'disable', result: 'disabled', severity: 'failure' })],
    })
    await wrapper.find('[data-incident-id] button[aria-expanded]').trigger('click')
    const detail = wrapper.find('[data-incident-detail]')
    expect(detail.text()).toContain('Auto-disabled')
    expect(detail.text()).toContain('Re-activate')
    expect(detail.text()).toContain('Adjust health policy')

    const reactivateButton = detail
      .findAll('button')
      .find((button) => button.text() === 'Re-activate')
    expect(reactivateButton).toBeDefined()
    await reactivateButton!.trigger('click')
    const dialog = wrapper.find('.ds-dialog')
    expect(dialog.exists()).toBe(true)
    const confirmButton = dialog
      .findAll('button')
      .find((button) => button.text() === 'Re-activate')
    await confirmButton!.trigger('click')
    await flushPromises()
    expect(api.activate).toHaveBeenCalledWith('heavy-ml')
  })

  it('filters by severity, plugin, period and search (DATA-003)', async () => {
    const { wrapper } = await mountMonitoring({
      incidents: [
        incident({ incident_id: 'inc_alert', plugin_id: 'alpha', action: 'alert' }),
        incident({
          incident_id: 'inc_disabled',
          plugin_id: 'beta',
          action: 'disable',
          result: 'disabled',
        }),
        incident({
          incident_id: 'inc_old',
          plugin_id: 'alpha',
          timestamp: '2026-12-01T10:00:00+00:00',
        }),
      ],
    })
    const header = wrapper.findComponent(MonitoringViewHeader)

    header.vm.$emit('update:severity', 'auto-disable')
    await flushPromises()
    expect(wrapper.findAll('[data-incident-id]')).toHaveLength(1)
    expect(wrapper.find('[data-incident-id]').attributes('data-incident-id')).toBe('inc_disabled')

    header.vm.$emit('update:severity', 'all')
    header.vm.$emit('update:plugin', 'alpha')
    await flushPromises()
    expect(wrapper.findAll('[data-incident-id]')).toHaveLength(2)

    header.vm.$emit('update:plugin', 'all')
    header.vm.$emit('update:period', '86400')
    await flushPromises()
    expect(wrapper.findAll('[data-incident-id]')).toHaveLength(2)

    header.vm.$emit('update:period', 'all')
    header.vm.$emit('update:search', 'beta')
    await flushPromises()
    expect(wrapper.findAll('[data-incident-id]')).toHaveLength(1)
  })

  it('shows a positive empty state while the cards stay active', async () => {
    const { wrapper } = await mountMonitoring({ incidents: [] })
    expect(wrapper.text()).toContain('No incidents in the selected period')
    expect(wrapper.find('[data-metric="overall"]').exists()).toBe(true)
  })
})

describe('monitoring — real time (CUI-1103) and loss (CUI-1104)', () => {
  it('updates only the affected plugin line and animates only the new incident', async () => {
    const events = new FakeEvents()
    const { wrapper, incidents, plugins } = await mountMonitoring({ events })
    events.emitState('open')
    await flushPromises()

    // Targeted health event: the side-panel line changes without a refetch.
    plugins[0] = overview({ status: 'healthy', consecutive_failures: 0 })
    events.emit('plugin.heavy-ml.health.changed', {
      plugin_id: 'heavy-ml',
      status: 'healthy',
      previous_status: 'failed',
      consecutive_failures: 0,
    })
    await flushPromises()
    const line = wrapper.find('[data-plugin-id="heavy-ml"]')
    expect(line.attributes('data-health-status')).toBe('healthy')

    // New incident arrives on the next read triggered by the event.
    incidents.unshift(
      incident({ incident_id: 'inc_new', timestamp: '2026-12-12T11:59:30+00:00' }),
    )
    await vi.advanceTimersByTimeAsync(150)
    await flushPromises()

    const rows = wrapper.findAll('[data-incident-id]')
    expect(rows[0]!.attributes('data-incident-id')).toBe('inc_new')
    expect(rows[0]!.attributes('data-entering')).toBe('true')
    expect(rows[1]!.attributes('data-entering')).toBe('false')

    await vi.advanceTimersByTimeAsync(500)
    expect(wrapper.find('[data-incident-id="inc_new"]').attributes('data-entering')).toBe('false')
  })

  it('keeps every datum and marks it stale when the WebSocket drops (CONN-002)', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountMonitoring({ events })
    events.emitState('open')
    await flushPromises()
    const before = wrapper.findAll('[data-incident-id]').length
    expect(before).toBeGreaterThan(0)

    events.emitState('closed')
    await flushPromises()

    expect(wrapper.findAll('[data-incident-id]')).toHaveLength(before)
    expect(wrapper.find('[data-status="disconnected"]').exists()).toBe(true)
    // CONN-002: the stale banner is explicit and timestamped, data stays.
    expect(wrapper.text()).toContain('Last data')
  })

  it('reconciles by GET after a reconnection (DEC-T13)', async () => {
    const events = new FakeEvents()
    const { wrapper, api } = await mountMonitoring({ events })
    events.emitState('open')
    await flushPromises()
    const calls = api.listHealthIncidents.mock.calls.length
    events.emitState('connecting')
    events.emitState('open')
    events.resume()
    await flushPromises()
    expect(api.listHealthIncidents.mock.calls.length).toBeGreaterThan(calls)
    expect(wrapper.find('[data-status="connected"]').exists()).toBe(true)
  })
})

describe('monitoring — failure states (ERR-004, EMPTY-007, UX-010)', () => {
  it('announces an API error with a per-zone Retry and stays usable', async () => {
    const { wrapper } = await mountMonitoring({ incidentsFail: true })
    expect(wrapper.text()).toContain('The Core API is unreachable')
    expect(wrapper.text()).toContain('The incident history is unavailable')
    const retry = wrapper
      .findAll('button')
      .filter((button) => button.text() === 'Retry')
    expect(retry.length).toBeGreaterThanOrEqual(1)
    // The rest of the page stays usable: cards and side panel are rendered.
    expect(wrapper.find('[data-metric="overall"]').exists()).toBe(true)
    expect(wrapper.find('[data-monitoring-plugins]').exists()).toBe(true)
  })

  it('keeps an unreachable plugin line with a precise tooltip, never an empty row (EMPTY-007)', async () => {
    const { wrapper } = await mountMonitoring({
      plugins: [
        overview({
          plugin_id: 'ghost',
          status: null,
          error: 'Health of plugin ghost is unavailable (KeyError)',
        }),
      ],
    })
    const line = wrapper.find('[data-plugin-id="ghost"]')
    expect(line.exists()).toBe(true)
    expect(line.text()).toContain('Health unavailable')
    expect(line.find('[aria-label="Health of plugin ghost is unavailable (KeyError)"]').exists()).toBe(
      true,
    )
  })

  it('switches the side panel to an overlay in the compact regime (1024 px, V-21)', async () => {
    window.innerWidth = 1024
    const { wrapper } = await mountMonitoring()
    // Compact: the panel is closed by default and opens as an overlay.
    expect(wrapper.find('.ds-side-panel').exists()).toBe(false)
    await wrapper.find('button[aria-label="Toggle the plugins panel"]').trigger('click')
    expect(wrapper.find('.ds-side-panel--overlay').exists()).toBe(true)
  })

  it('renders skeletons while the first reads are pending (EMPTY-002)', async () => {
    const never = new Promise(() => {})
    const api = {
      getHealth: () => never,
      listHealthIncidents: () => never,
      listHealthPlugins: () => never,
      activate: () => never,
    } as unknown as MonitoringApi
    const wrapper = mount(MonitoringPage, { props: { api } })
    await flushPromises()
    expect(wrapper.findAll('.mon-metrics__grid .ds-skeleton').length).toBe(6)
  })
})

describe('monitoring — header indicator (CUI-202/207)', () => {
  it('aggregates the plugin health over the Core state and opens /monitoring', async () => {
    const wrapper = mount(SystemStatus, {
      props: {
        snapshot: {
          status: 'running',
          components: [{ name: 'http-server', state: 'running' }],
          observedAt: NOW,
          reason: null,
          pluginHealth: { degraded: 1, failed: 2, tracked: 5 },
        },
      },
    })
    // A failed plugin wins over the healthy Core lifecycle.
    expect(wrapper.find('[data-health-state="failed"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('2 failed')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('open')).toHaveLength(1)
  })

  it('renders a degraded health as the canonical running state + warning, never a tenth state', () => {
    const wrapper = mount(SystemStatus, {
      props: {
        snapshot: {
          status: 'running',
          components: [],
          observedAt: NOW,
          reason: null,
          pluginHealth: { degraded: 1, failed: 0, tracked: 2 },
        },
      },
    })
    const button = wrapper.find('button')
    expect(button.attributes('data-health-state')).toBe('running')
    expect(button.attributes('data-warning')).toBe('true')
    expect(wrapper.text()).toContain('1 degraded')
  })
})

describe('monitoring — pure projections (nine states, COLOR-STATE-003)', () => {
  it('maps a degraded health to running + warning and a failed one to failed', () => {
    expect(pluginHealthState(overview({ status: 'degraded' }))).toEqual({
      state: 'running',
      warning: true,
    })
    expect(pluginHealthState(overview({ status: 'failed' }))).toEqual({
      state: 'failed',
      warning: false,
    })
    expect(pluginHealthState(overview({ state: 'disabled', status: 'healthy' }))).toEqual({
      state: 'offline',
      warning: false,
    })
    expect(pluginHealthState(overview({ error: 'boom', status: null }))).toEqual({
      state: 'unknown',
      warning: false,
    })
  })

  it('never keeps a stack-shaped cause', () => {
    expect(structuredCause('ValueError: x\nTraceback (most recent call last):\n  File "a.py"')).toBe(
      'ValueError: x',
    )
  })
})

describe('monitoring — a11y (V-27, V-29, A11Y-011)', () => {
  it('announces new incidents through a polite live region', async () => {
    const events = new FakeEvents()
    const { wrapper, incidents } = await mountMonitoring({ events })
    const live = wrapper.find('[data-monitoring-live]')
    expect(live.attributes('aria-live')).toBe('polite')
    events.emit('plugin.heavy-ml.health.changed', { plugin_id: 'heavy-ml', status: 'failed' })
    incidents.unshift(incident({ incident_id: 'inc_live' }))
    await vi.advanceTimersByTimeAsync(150)
    await flushPromises()
    expect(wrapper.find('[data-monitoring-live]').text()).toContain('new incident')
  })

  it('the detail toggle is a real button carrying aria-expanded/aria-controls', async () => {
    const { wrapper } = await mountMonitoring()
    const toggle = wrapper.find('[data-incident-id] button[aria-expanded]')
    expect(toggle.attributes('aria-controls')).toBe('incident-detail-inc_1')
  })
})
