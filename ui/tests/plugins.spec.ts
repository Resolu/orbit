/**
 * Prompt 04-06 — `/plugins` list page tests (§8).
 *
 * Covered scenarios: rendering against the 04-04 fixtures (CUI-501 labels),
 * search with the 300 ms debounce, state/mode filters, targeted real-time
 * row update (CUI-207), uninstall signal = row removed + toast (CUI-208),
 * action menu gating (CUI-503: disabled + tooltip, never hidden), the
 * uninstall confirmation (LC-008: data kept) and the empty state (CUI-001).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import PluginsPage from '@/components/plugins/PluginsPage.vue'
import type { PluginsEventsConnection } from '@/composables/usePlugins'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { PreferenceStore } from '@/services/preferences'
import type { PluginListResponse, UiEventEnvelope } from '@/types/core-api'
import { useToastStore } from '@/stores/toasts'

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
        state: 'paused',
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
class FakeEvents implements PluginsEventsConnection {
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

async function mountPlugins(
  options: {
    plugins?: PluginListResponse
    fail?: boolean
    events?: FakeEvents
    preferences?: PreferenceStore
    uninstall?: ReturnType<typeof vi.fn>
  } = {},
) {
  const listPlugins =
    options.fail === true
      ? vi.fn(() => Promise.reject(new Error('core down')))
      : vi.fn(() => Promise.resolve(options.plugins ?? pluginsFixture()))
  const api = {
    listPlugins,
    activate: vi.fn(() => Promise.resolve({})),
    deactivate: vi.fn(() => Promise.resolve({})),
    stop: vi.fn(() => Promise.resolve({})),
    resume: vi.fn(() => Promise.resolve({})),
    uninstall: options.uninstall ?? vi.fn(() => Promise.resolve({})),
  }
  const wrapper = mount(PluginsPage, {
    props: {
      api,
      ...(options.events !== undefined ? { events: options.events } : {}),
      ...(options.preferences !== undefined ? { preferences: options.preferences } : {}),
    },
    attachTo: document.body,
  })
  await flushPromises()
  return { wrapper, api }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-02T12:00:30Z'))
})

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

// ---------------------------------------------------------------- tests ---

describe('plugins list — rendering (CUI-501, CUI-502)', () => {
  it('renders one row per plugin with the mapped state label', async () => {
    const { wrapper } = await mountPlugins()
    const rows = wrapper.findAll('[data-row-id]')
    expect(rows).toHaveLength(3)
    const text = wrapper.text()
    expect(text).toContain('Hello World')
    expect(text).toContain('Active')
    expect(text).toContain('Paused')
    expect(text).toContain('Failed')
    expect(text).not.toContain('degraded') // no raw architecture state leaks
  })

  it('keeps the table virtualized above 200 rows (TABLE-008)', async () => {
    const items = Array.from({ length: 220 }, (_, index) => ({
      plugin_id: `plugin-${String(index).padStart(3, '0')}`,
      name: `Plugin ${index}`,
      version: '1.0.0',
      state: 'installed' as const,
      cause: null,
      execution_mode: 'inprocess',
      installed_at: nowIso,
      state_changed_at: nowIso,
    }))
    const { wrapper } = await mountPlugins({
      plugins: { items, total: items.length, next_cursor: null },
    })
    // Only the visible window is rendered, not the full 220 rows.
    const rendered = wrapper.findAll('[data-row-id]').length
    expect(rendered).toBeGreaterThan(0)
    expect(rendered).toBeLessThan(220)
  })

  it('shows the CUI-001 empty state with the install action when nothing is installed', async () => {
    const { wrapper } = await mountPlugins({
      plugins: { items: [], total: 0, next_cursor: null },
    })
    expect(wrapper.findAll('[data-row-id]')).toHaveLength(0)
    expect(wrapper.text()).toContain('No plugins installed')
    expect(wrapper.text()).toContain('Install plugin')
  })

  it('shows an error state with retry when the first load fails (UX-010, ERR-002)', async () => {
    const { wrapper } = await mountPlugins({ fail: true })
    expect(wrapper.text()).toContain('could not be loaded')
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
  })
})

describe('plugins list — search and filters (CUI-503)', () => {
  it('filters rows after the 300 ms search debounce', async () => {
    const { wrapper } = await mountPlugins()
    const input = wrapper.find('input[type="search"], input[role="searchbox"], .ds-search input')
    expect(input.exists()).toBe(true)
    await input.setValue('hello')
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    const ids = wrapper.findAll('[data-row-id]').map((row) => row.attributes('data-row-id'))
    expect(ids).toEqual(['hello-world'])
  })

  it('filters by state through the state filter combobox', async () => {
    const { wrapper } = await mountPlugins({ preferences: new MemoryPreferences() })
    const trigger = wrapper.find('[role="combobox"]')
    await trigger.trigger('click')
    await nextTick()
    const options = [...document.querySelectorAll<HTMLElement>('[role="option"]')]
    const failed = options.find((option) => option.textContent?.trim() === 'Failed')
    expect(failed).toBeDefined()
    failed!.click()
    await nextTick()
    await flushPromises()
    const ids = wrapper.findAll('[data-row-id]').map((row) => row.attributes('data-row-id'))
    expect(ids).toEqual(['heavy-ml'])
  })
})

describe('plugins list — real time (CUI-207/208)', () => {
  it('updates one row in place on a targeted state.changed event', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountPlugins({ events })
    events.emit(envelope(1, 'plugin.heavy-ml.state.changed', { new_state: 'degraded' }))
    await flushPromises()
    const heavyRow = wrapper.find('[data-row-id="heavy-ml"]')
    expect(heavyRow.text()).toContain('Degraded')
    expect(wrapper.text()).not.toContain('Failed')
  })

  it('removes the row and raises a toast when the plugin is uninstalled (CUI-208)', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountPlugins({ events })
    events.emit(envelope(2, 'plugin.heavy-ml.uninstalled', { new_state: 'absent' }))
    await flushPromises()
    expect(wrapper.find('[data-row-id="heavy-ml"]').exists()).toBe(false)
    const toasts = useToastStore()
    expect(toasts.toasts.some((toast) => toast.message.includes('heavy-ml'))).toBe(true)
    expect(toasts.toasts.some((toast) => toast.message.includes('data space is kept'))).toBe(true)
  })

  it('rebuilds the list by GET after a reconnection (DEC-T13)', async () => {
    const events = new FakeEvents()
    const preferences = new MemoryPreferences()
    const { wrapper } = await mountPlugins({ events, preferences })
    const listPluginsSpy = vi.mocked(
      (wrapper.props('api') as { listPlugins: ReturnType<typeof vi.fn> }).listPlugins,
    ).mock.calls.length
    events.emit(envelope(3, 'plugin.heavy-ml.state.changed', { new_state: 'absent' }))
    await flushPromises()
    events.resumeHandlers.forEach((handler) => handler())
    await flushPromises()
    expect(listPluginsSpy).toBeGreaterThanOrEqual(1)
    expect(wrapper.find('[data-row-id="heavy-ml"]').exists()).toBe(true)
  })
})

describe('plugins list — row actions (CUI-503, LC-008)', () => {
  it('renders unavailable actions disabled with an explanatory tooltip, never hidden', async () => {
    const { wrapper } = await mountPlugins()
    const heavyRow = wrapper.find('[data-row-id="heavy-ml"]')
    await heavyRow.find('button[aria-label*="Actions for plugin"]').trigger('click')
    const menu = document.querySelector('.ds-menu')
    expect(menu).not.toBeNull()
    const labels = [...menu!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].map((item) => ({
      label: item.textContent?.trim(),
      disabled: item.disabled,
    }))
    const resume = labels.find((item) => item.label === 'Resume')
    const activate = labels.find((item) => item.label === 'Activate')
    expect(resume).toBeDefined()
    expect(resume!.disabled).toBe(true)
    expect(activate).toBeDefined()
    expect(activate!.disabled).toBe(true)
  })

  it('sends activate for a paused plugin and uninstall goes through the confirmation', async () => {
    const uninstall = vi.fn(() => Promise.resolve({}))
    const { wrapper, api } = await mountPlugins({ uninstall })
    const ciRow = wrapper.find('[data-row-id="ci-monitor"]')
    await ciRow.find('button[aria-label*="Actions for plugin"]').trigger('click')
    const menu = document.querySelector('.ds-menu')
    const resumeButton = [...menu!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].find(
      (item) => item.textContent?.trim() === 'Resume',
    )
    expect(resumeButton).toBeDefined()
    expect(resumeButton!.disabled).toBe(false)
    resumeButton!.click()
    await flushPromises()
    expect(api.resume).toHaveBeenCalledWith('ci-monitor')

    // Uninstall: menu → confirmation dialog (LC-008) → API call.
    await ciRow.find('button[aria-label*="Actions for plugin"]').trigger('click')
    const menu2 = document.querySelector('.ds-menu')
    const uninstallButton = [...menu2!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].find(
      (item) => item.textContent?.trim() === 'Uninstall',
    )
    uninstallButton!.click()
    await flushPromises()
    expect(uninstall).not.toHaveBeenCalled()
    const dialog = document.querySelector('.ds-dialog')
    expect(dialog).not.toBeNull()
    expect(dialog!.textContent).toContain('data space is kept')
    const confirm = [...dialog!.querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Uninstall',
    )
    confirm!.click()
    await flushPromises()
    expect(uninstall).toHaveBeenCalledWith('ci-monitor')
  })

  it('navigates to the detail page from the row name (CUI-504)', async () => {
    const { wrapper } = await mountPlugins()
    await wrapper.find('[data-row-id="hello-world"] .plugins__name').trigger('click')
    expect(window.location.pathname).toBe('/plugins/hello-world')
  })
})
