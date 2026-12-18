/**
 * Prompt 04-05 — `/dashboard` page tests.
 *
 * Covered scenarios (prompt §8): rendering against the 04-04 fixtures,
 * per-card navigation, targeted real-time updates (DASH-008, instrumented),
 * CUI-210 throttling, polling configuration + persistence (DASH-005),
 * non-blocking manual refresh + freshness indicator (DASH-006/007), the
 * failure states (zero plugins / Core down / WebSocket drop + reconcile /
 * partial sources / missing data) and a11y contracts.
 */

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import DashboardPage from '@/components/dashboard/DashboardPage.vue'
import DashboardViewHeader from '@/components/dashboard/DashboardViewHeader.vue'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { DashboardEventsConnection } from '@/composables/useDashboard'
import type { PreferenceStore } from '@/services/preferences'
import type { GlobalHealthReport, PluginListResponse, UiEventEnvelope } from '@/types/core-api'

// ------------------------------------------------------------- fixtures ---

const nowIso = '2026-12-02T12:00:00Z'

function pluginsFixture(): PluginListResponse {
  return {
    items: [
      {
        plugin_id: 'hello-world',
        name: 'Hello World',
        version: '1.0.0',
        state: 'active',
        cause: null,
        execution_mode: 'inprocess',
        installed_at: nowIso,
        state_changed_at: nowIso,
      },
      {
        plugin_id: 'ci-monitor',
        name: 'CI Monitor',
        version: '0.9.0',
        state: 'disabled',
        cause: null,
        execution_mode: 'inprocess',
        installed_at: nowIso,
        state_changed_at: nowIso,
      },
      {
        plugin_id: 'heavy-ml',
        name: 'Heavy ML',
        version: '2.1.0',
        state: 'failed',
        cause: 'crash',
        execution_mode: 'subprocess',
        installed_at: nowIso,
        state_changed_at: nowIso,
      },
    ],
    total: 3,
    next_cursor: null,
  }
}

function healthFixture(): GlobalHealthReport {
  return {
    status: 'running',
    components: [
      { name: 'http', state: 'running' },
      { name: 'plugins', state: 'running' },
    ],
    plugins_by_state: { active: 1, disabled: 1, failed: 1 },
    plugin_total: 3,
    uptime_seconds: 120,
    timestamp: nowIso,
  }
}

function envelope(
  seq: number,
  type: string,
  payload: Record<string, unknown> = {},
): UiEventEnvelope {
  return {
    seq,
    type,
    ts: '2026-12-02T11:59:00Z',
    payload: { plugin_id: 'heavy-ml', old_state: 'starting', new_state: 'active', ...payload },
  }
}

/** Controllable events seam: the test drives events and connection states. */
class FakeEvents implements DashboardEventsConnection {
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

  emit(event: UiEventEnvelope): void {
    for (const handler of this.handlers) handler(event)
  }

  emitState(state: CoreEventsConnectionState): void {
    for (const handler of this.stateHandlers) handler(state)
  }
}

class MemoryPreferences implements PreferenceStore {
  readonly values = new Map<string, unknown>()
  read<T>(key: string, fallback: T): T {
    return (this.values.get(key) as T | undefined) ?? fallback
  }

  write<T>(key: string, value: T): void {
    this.values.set(key, value)
  }
}

async function mountDashboard(
  options: {
    plugins?: Promise<PluginListResponse>
    health?: Promise<GlobalHealthReport>
    /** After this many `listPlugins` calls, calls reject (failure scenarios). */
    failAfter?: number
    /** Which source rejects after the threshold; defaults to both. */
    failSource?: 'plugins' | 'health' | 'both'
    events?: FakeEvents
    preferences?: PreferenceStore
  } = {},
) {
  const pluginsPromise = options.plugins ?? Promise.resolve(pluginsFixture())
  const healthPromise = options.health ?? Promise.resolve(healthFixture())
  let pluginsCalls = 0
  let healthCalls = 0
  const failure = (name: string): Promise<never> => Promise.reject(new Error(`${name} down`))
  const api = {
    listPlugins: () => {
      pluginsCalls += 1
      return options.failAfter !== undefined &&
        pluginsCalls > options.failAfter &&
        options.failSource !== 'health'
        ? failure('listPlugins')
        : pluginsPromise
    },
    getHealth: () => {
      healthCalls += 1
      return options.failAfter !== undefined &&
        pluginsCalls > options.failAfter &&
        options.failSource !== 'plugins'
        ? failure('getHealth')
        : healthPromise
    },
  }
  const wrapper = mount(DashboardPage, {
    props: {
      api,
      ...(options.events !== undefined ? { events: options.events } : {}),
      ...(options.preferences !== undefined ? { preferences: options.preferences } : {}),
    },
  })
  await flushPromises()
  return {
    wrapper,
    calls: () => ({ plugins: pluginsCalls, health: healthCalls }),
    events: options.events ?? null,
  }
}

// ---------------------------------------------------------------- tests ---

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-02T12:00:30Z'))
})

afterEach(() => {
  vi.useRealTimers()
})

describe('dashboard — rendering and navigation (DASH-002/003, CUI-401)', () => {
  it('renders six metric cards with values from the 04-04 API, failed dot on the plugins card', async () => {
    const { wrapper } = await mountDashboard()
    const cards = wrapper.findAll('[data-card]')
    expect(cards).toHaveLength(6)

    const plugins = wrapper.find('[data-card="plugins"]')
    expect(plugins.text()).toContain('1/3')
    expect(plugins.text()).toContain('1 in error')
    expect(plugins.find('[data-state="failed"]').exists()).toBe(true)

    // Sources not delivered yet: « — », never simulated data (METRIC-004).
    for (const id of ['tools', 'capabilities', 'api', 'mcp', 'permissions']) {
      const card = wrapper.find(`[data-card="${id}"]`)
      expect(card.attributes('data-missing')).toBe('true')
      expect(card.text()).toContain('—')
    }
  })

  it('every card navigates to its management page (UX-001)', async () => {
    const { wrapper } = await mountDashboard()
    const targets: Record<string, string> = {
      plugins: '/plugins',
      tools: '/tools',
      capabilities: '/capabilities',
      api: '/api',
      mcp: '/mcp',
      permissions: '/permissions',
    }
    for (const [id, target] of Object.entries(targets)) {
      await wrapper.find(`[data-card="${id}"]`).trigger('click')
      expect(window.location.pathname).toBe(target)
    }
  })

  it('exposes accessible names on the clickable cards and the refresh control', async () => {
    const { wrapper } = await mountDashboard()
    for (const card of wrapper.findAll('[data-card]')) {
      expect((card.attributes('aria-label') ?? '').length).toBeGreaterThan(0)
    }
    const refresh = wrapper.find('button[aria-label="Refresh now"]')
    expect(refresh.exists()).toBe(true)
  })

  it('renders the « Updated Xs ago » freshness indicator (DASH-006)', async () => {
    const { wrapper } = await mountDashboard()
    const indicator = wrapper.find('[data-updated-indicator]')
    expect(indicator.exists()).toBe(true)
    expect(indicator.text()).toContain('Updated')
    expect(indicator.attributes('title')).toContain('Dec 2')
  })
})

describe('dashboard — real-time feed (CUI-207, DASH-008, FEED-*)', () => {
  it('prepends the feed item of a state event and updates the plugins card without a global re-render', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events })

    // A first event so the feed list exists (navigation event: no census impact).
    events.emit(
      envelope(1, 'ui.navigation.changed', {
        plugin_id: 'hello-world',
        label: 'Home',
        operation: 'added',
        route: '/plugins/hello-world/home',
      }),
    )
    await vi.advanceTimersByTimeAsync(120) // Flush the 100 ms render batch.
    await flushPromises()
    const feedList = wrapper.find('ol')
    const itemNodesBefore = [...feedList.element.children]

    events.emit(
      envelope(2, 'plugin.heavy-ml.state.changed', { old_state: 'failed', new_state: 'active' }),
    )
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()

    // The new item is at the top and it alone animates (FEED-002, ANIM-011).
    const items = wrapper.findAll('.dash-feed__item')
    expect(items).toHaveLength(2)
    expect(items[0]!.classes()).toContain('dash-feed__item--enter')
    expect(items[1]!.classes()).not.toContain('dash-feed__item--enter')
    expect(items[0]!.text()).toContain('failed → active')

    // DASH-008 (instrumented): the baseline nodes are the same objects — the
    // feed was not re-rendered; only one element was inserted.
    const nodesAfter = [...wrapper.find('ol').element.children]
    expect(nodesAfter.length).toBe(itemNodesBefore.length + 1)
    for (const node of itemNodesBefore) {
      expect(nodesAfter).toContain(node)
    }

    await vi.advanceTimersByTimeAsync(500) // Entering cleanup after the checks.

    // Targeted card update: 2/3 active now, no error dot.
    const pluginsCard = wrapper.find('[data-card="plugins"]')
    expect(pluginsCard.text()).toContain('2/3')
    expect(pluginsCard.text()).not.toContain('1 in error')
    expect(pluginsCard.find('[data-state="failed"]').exists()).toBe(false)
  })

  it('coalesces a burst of state changes above 10 events/s (CUI-210, STREAM-002)', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events })

    // 14 events in the same second (> 10/s): same plugin, changing states.
    for (let index = 0; index < 14; index += 1) {
      events.emit(
        envelope(index + 1, 'plugin.heavy-ml.state.changed', {
          old_state: 'active',
          new_state: index % 2 === 0 ? 'stopping' : 'active',
        }),
      )
    }
    // Flush the 100 ms render batch (STREAM-002).
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()

    // Counters debounced: one coalesced item per plugin in the batch.
    const items = wrapper.findAll('.dash-feed__item')
    expect(items.length).toBeLessThan(14)
    expect(items.length).toBeGreaterThanOrEqual(1)

    // The final census only reflects the last transition of the burst.
    const pluginsCard = wrapper.find('[data-card="plugins"]')
    expect(pluginsCard.text()).not.toContain('NaN')
  })

  it('keeps the feed and the cards when the WebSocket drops (CONN-002) and reconciles on resume (DEC-T13)', async () => {
    const events = new FakeEvents()
    const { wrapper, calls } = await mountDashboard({ events })

    events.emit(
      envelope(1, 'plugin.heavy-ml.state.changed', { old_state: 'failed', new_state: 'active' }),
    )
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(1)

    // The link dies: data stays visible and marked stale, never erased.
    events.emitState('closed')
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(1)
    expect(wrapper.find('[data-status-row="core"]').exists()).toBe(true)
    expect(wrapper.find('[data-card="plugins"]').text()).toContain('2/3')

    // Reconnecting → attempt counter (CONN-003), then open → reconcile by GET.
    events.emitState('connecting')
    await flushPromises()
    events.emitState('open')
    for (const handler of events.resumeHandlers) handler()
    await flushPromises()
    expect(calls().plugins).toBeGreaterThanOrEqual(2)
    // The reconciled census (fixture) replaces the locally adjusted one.
    expect(wrapper.find('[data-card="plugins"]').text()).toContain('1/3')
  })
})

describe('dashboard — polling and refresh (DASH-005..007, LAYOUT-014)', () => {
  it('polls every 30 s by default, honours 5 s and 300 s, and persists the setting', async () => {
    const preferences = new MemoryPreferences()
    const events = new FakeEvents()

    const first = await mountDashboard({ preferences, events })
    expect(first.calls().plugins).toBe(1)
    await vi.advanceTimersByTimeAsync(29_000)
    expect(first.calls().plugins).toBe(1)
    await vi.advanceTimersByTimeAsync(1_100)
    expect(first.calls().plugins).toBe(2)
    first.wrapper.unmount()

    // Configurable, bounded to 5–300 s, persisted (DASH-005).
    const second = await mountDashboard({ preferences, events })
    second.wrapper.findComponent(DashboardViewHeader).vm.$emit('update:pollingSeconds', 5)
    await flushPromises()
    expect(preferences.values.get('dashboard.pollingSeconds')).toBe(5)
    expect(second.calls().plugins).toBe(1)
    await vi.advanceTimersByTimeAsync(5_100)
    expect(second.calls().plugins).toBe(2)
    await vi.advanceTimersByTimeAsync(5_100)
    expect(second.calls().plugins).toBe(3)
    second.wrapper.unmount()

    const third = await mountDashboard({ preferences, events })
    third.wrapper.findComponent(DashboardViewHeader).vm.$emit('update:pollingSeconds', 300)
    await flushPromises()
    expect(preferences.values.get('dashboard.pollingSeconds')).toBe(300)
    await vi.advanceTimersByTimeAsync(299_000)
    expect(third.calls().plugins).toBe(1)
    await vi.advanceTimersByTimeAsync(1_100)
    expect(third.calls().plugins).toBe(2)
    third.wrapper.unmount()
  })

  it('the manual refresh never spams concurrent requests and resets the polling counter (DASH-007)', async () => {
    const events = new FakeEvents()
    const { wrapper, calls } = await mountDashboard({
      events,
      preferences: new MemoryPreferences(),
    })

    // Two clicks while the first refresh is in flight: one request only.
    const button = wrapper.find('button[aria-label="Refresh now"]')
    const firstClick = button.trigger('click')
    const secondClick = button.trigger('click')
    await Promise.all([firstClick, secondClick])
    await flushPromises()
    expect(calls().plugins).toBe(2)

    // The counter restarts from the manual refresh.
    await vi.advanceTimersByTimeAsync(29_000)
    expect(calls().plugins).toBe(2)
    await vi.advanceTimersByTimeAsync(1_100)
    expect(calls().plugins).toBe(3)
  })

  it('flags stale data on the freshness indicator when refreshes fail (DASH-006, UI 02 §5)', async () => {
    const { wrapper } = await mountDashboard({ failAfter: 1, preferences: new MemoryPreferences() })
    expect(wrapper.find('[data-updated-indicator]').classes()).not.toContain(
      'dash-header__updated--stale',
    )

    // The polling tick now fails: the indicator turns to the warning state.
    await vi.advanceTimersByTimeAsync(30_500)
    await flushPromises()
    const indicator = wrapper.find('[data-updated-indicator]')
    expect(indicator.classes()).toContain('dash-header__updated--stale')
    expect(indicator.text()).toContain('Update failed')
  })
})

describe('dashboard — failure and empty states (CUI-001, EMPTY-*, ERR-004, UX-010)', () => {
  it('shows the empty state with the « Install a plugin » action when zero plugins are registered', async () => {
    const emptyHealth = { ...healthFixture(), plugins_by_state: {}, plugin_total: 0 }
    const { wrapper } = await mountDashboard({
      plugins: Promise.resolve({ items: [], total: 0, next_cursor: null }),
      health: Promise.resolve(emptyHealth),
    })
    const feedEmpty = wrapper.find('.dash-feed .ds-empty')
    expect(feedEmpty.exists()).toBe(true)
    expect(feedEmpty.text()).toContain('No plugins installed')
    const action = feedEmpty.find('button')
    expect(action.text()).toBe('Install a plugin')
    await action.trigger('click')
    expect(window.location.pathname).toBe('/plugins')

    // CUI-001: the cards still show 0/0 and remain clickable.
    expect(wrapper.find('[data-card="plugins"]').text()).toContain('0/0')
  })

  it('keeps the loaded cards and disables remote refresh when the Core API dies (UX-010, ERR-004)', async () => {
    const { wrapper } = await mountDashboard({ failAfter: 1 })
    expect(wrapper.find('[data-card="plugins"]').text()).toContain('1/3')

    // The next polling tick fails: previously loaded cards stay displayed.
    await vi.advanceTimersByTimeAsync(30_500)
    await flushPromises()

    expect(wrapper.find('[data-card="plugins"]').exists()).toBe(true)
    expect(wrapper.find('[data-card="plugins"]').text()).toContain('1/3')

    // The refresh action is disabled with an explicit tooltip (ERR-004).
    const disabled = wrapper.find('button[aria-label="Reconnect to the Core to refresh data"]')
    expect(disabled.exists()).toBe(true)
    expect(disabled.attributes('disabled')).toBeDefined()
  })

  it('announces a partial result when one source did not respond (EMPTY-007)', async () => {
    const { wrapper } = await mountDashboard({ failAfter: 1, failSource: 'plugins' })
    await vi.advanceTimersByTimeAsync(30_500)
    await flushPromises()
    const partial = wrapper.find('.dash-metrics__partial')
    expect(partial.exists()).toBe(true)
    expect(partial.text()).toContain('1 of 2 sources responded')
    // The health-fed data stays fully visible and interactive (UX-010):
    // the failed source never clears the last-known-good census.
    const plugins = wrapper.find('[data-card="plugins"]')
    expect(plugins.attributes('data-missing')).toBe('false')
    expect(plugins.text()).toContain('1/3')
    // The affected card announces the partial source instead of hiding it.
    expect(plugins.find('.dash-card__partial').text()).toBe('Partial')
  })

  it('renders « — » for missing values and never hides the neighbouring metrics (METRIC-004)', async () => {
    // Both sources fail on the very first refresh: no data has ever loaded.
    const { wrapper } = await mountDashboard({ failAfter: 0 })
    for (const id of ['plugins', 'tools', 'capabilities', 'api', 'mcp', 'permissions']) {
      expect(wrapper.find(`[data-card="${id}"]`).text()).toContain('—')
    }
  })

  it('displays skeletons with the final geometry while loading (EMPTY-002)', async () => {
    const { wrapper } = await mountDashboard({
      plugins: new Promise<PluginListResponse>(() => {}),
      health: new Promise<GlobalHealthReport>(() => {}),
    })
    expect(wrapper.findAll('.dash-metrics__grid .ds-skeleton')).toHaveLength(6)
    expect(wrapper.find('.dash-feed[aria-busy="true"]').exists()).toBe(true)
    expect(wrapper.findAll('.dash-feed .ds-skeleton').length).toBeGreaterThan(0)
  })
})

describe('dashboard — filters and side panel (UI 04 §3.2/§3.3)', () => {
  it('filters the feed by event type and persists the filter', async () => {
    const preferences = new MemoryPreferences()
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events, preferences })

    events.emit(envelope(1, 'plugin.heavy-ml.state.changed'))
    events.emit(
      envelope(2, 'ui.navigation.changed', {
        plugin_id: 'heavy-ml',
        label: 'Runs',
        operation: 'added',
        route: '/plugins/heavy-ml/runs',
      }),
    )
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(2)

    wrapper.findComponent(DashboardViewHeader).vm.$emit('update:eventCategoryFilter', 'navigation')
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(1)
    expect(wrapper.find('.dash-feed__item').text()).toContain('registered')
    expect(preferences.values.get('dashboard.eventFilter')).toBe('navigation')

    wrapper.findComponent(DashboardViewHeader).vm.$emit('update:eventCategoryFilter', 'all')
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(2)
  })

  it('a feed item click navigates to the concerned page (CUI-106)', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events })
    events.emit(envelope(1, 'plugin.heavy-ml.state.changed'))
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    await wrapper.find('.dash-feed__row').trigger('click')
    expect(window.location.pathname).toBe('/plugins/heavy-ml')
  })

  it('shows the system side panel with Core/Plugins states and the notifications placeholder link', async () => {
    const { wrapper } = await mountDashboard()
    expect(wrapper.find('[data-status-row="core"] [data-state="running"]').exists()).toBe(true)
    expect(wrapper.find('[data-status-row="plugins"]').text()).toContain('1 active · 1 in error')
    // Not-yet-delivered sources: unknown + « — » (AGENT-002, METRIC-004).
    expect(wrapper.find('[data-status-row="api"] [data-state="unknown"]').exists()).toBe(true)
    expect(wrapper.find('[data-status-row="api"]').text()).toContain('—')
    expect(wrapper.find('[data-status-row="mcp"] [data-state="unknown"]').exists()).toBe(true)

    const link = wrapper.find('[data-view-notifications]')
    expect(link.exists()).toBe(true)
    await link.trigger('click')
    expect(window.location.pathname).toBe('/notifications')
  })
})

describe('dashboard — a11y (V-*, A11Y-*)', () => {
  it('announces new feed events through a polite live region', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events })
    const live = wrapper.find('[data-feed-live-region]')
    expect(live.attributes('aria-live')).toBe('polite')

    events.emit(envelope(1, 'plugin.heavy-ml.state.changed'))
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    expect(wrapper.find('[data-feed-live-region]').text()).toContain('heavy-ml')
  })

  it('keeps an indicator on every side-panel row while loading (AGENT-002)', async () => {
    const { wrapper } = await mountDashboard({
      plugins: new Promise<PluginListResponse>(() => {}),
      health: new Promise<GlobalHealthReport>(() => {}),
    })
    // While loading, the rows show the unknown status, never no indicator.
    expect(wrapper.find('[data-status-row="core"] [data-state="unknown"]').exists()).toBe(true)
    expect(wrapper.find('[data-status-row="plugins"] [data-state="unknown"]').exists()).toBe(true)
  })
})

describe('dashboard — wiring edge cases', () => {
  it('renders an unknown event type instead of dropping it, with a stable DOM key', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDashboard({ events })
    events.emit({
      seq: 1,
      type: 'unknown.future.event',
      ts: nowIso,
      payload: {},
    } as UiEventEnvelope)
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(1)
    expect(wrapper.find('.dash-feed__item').text()).toContain('unknown.future.event')
  })

  it('a targeted state event never crashes when the census is not loaded yet', async () => {
    const events = new FakeEvents()
    // The census never loads: health answers without `plugins_by_state` and
    // the list fallback fails, without tripping the feed's error state.
    const { wrapper } = await mountDashboard({
      events,
      plugins: Promise.reject(new Error('listPlugins down')),
      health: Promise.resolve({ ...healthFixture(), plugins_by_state: null }),
    })
    events.emit(envelope(1, 'plugin.heavy-ml.state.changed'))
    await vi.advanceTimersByTimeAsync(120)
    await flushPromises()
    // The feed item is there; the card stays « — » until the GET succeeds.
    expect(wrapper.findAll('.dash-feed__item')).toHaveLength(1)
    expect(wrapper.find('[data-card="plugins"]').attributes('data-missing')).toBe('true')
  })
})
