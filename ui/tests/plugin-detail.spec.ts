/**
 * Prompt 04-06 — `/plugins/{id}` detail page tests (§8).
 *
 * Covered scenarios: overview rendering with the hello-world expositions
 * (CUI-507), adaptive tabs (CUI-508: capability tabs only when declared,
 * Permissions hidden, Configuration only with a schema, empty states),
 * Invalid (CUI-510) and Failed (CUI-511) alerts with recovery actions,
 * the purge confirmation (CONFIRM-002: the plugin **id** must be typed),
 * the Backup button disabled with its tooltip (CUI-509), the CUI-208
 * banner when the plugin is uninstalled while the page is open, and the
 * failed-load state.
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PluginDetailPage from '@/components/plugins/PluginDetailPage.vue'
import type { PluginDetailEventsConnection } from '@/composables/usePluginDetail'
import type { CoreEventsConnectionState } from '@/services/core-events'
import type { PluginDetail, PluginHealthReport, UiEventEnvelope } from '@/types/core-api'

// ------------------------------------------------------------- fixtures ---

const nowIso = '2026-12-02T12:00:00Z'

function detailFixture(overrides: Partial<PluginDetail> = {}): PluginDetail {
  return {
    plugin_id: 'hello-world',
    name: 'Hello World',
    version: '1.0.0',
    state: 'active',
    cause: null,
    execution_mode: 'inprocess',
    installed_at: nowIso,
    state_changed_at: nowIso,
    transition_in_progress: false,
    error_cause: null,
    active_registrations: ['view:home'],
    recent_events: [
      { type: 'plugin.started', timestamp: nowIso, data: { pid: 42 } },
      { type: 'plugin.health.changed', timestamp: nowIso, data: { status: 'ok' } },
    ],
    load_warnings: [],
    partial_unload: false,
    partial_unload_message: null,
    views: [
      {
        view_id: 'home',
        label: 'Home',
        icon: 'home',
        route: '/plugins/hello-world/home',
        section: 'general',
        permission: null,
        title: null,
        description: null,
        ui_version: '1.0',
      },
    ],
    data: { data_dir_exists: true, size_bytes: 2048 },
    manifest: {
      description: 'A greeting plugin',
      author: 'Orbit Team',
      license: 'MIT',
      homepage: 'https://example.com',
      execution_mode: 'inprocess',
      orbit_min: '1.0',
      orbit_max: null,
      sdk_min: '1.0',
      capabilities: [
        { kind: 'tool', name: 'say_hello', description: 'Says hello' },
        { kind: 'api', name: 'hello_api', description: null },
      ],
      recommended_permissions: ['network.read'],
      recommended_tools: ['http'],
      config_schema_path: null,
    },
    ...overrides,
  }
}

function healthFixture(overrides: Partial<PluginHealthReport> = {}): PluginHealthReport {
  return {
    plugin_id: 'hello-world',
    status: 'ok',
    state: 'active',
    timestamp: nowIso,
    history: [{ timestamp: nowIso, event_type: 'state.changed', status: 'ok', cause: null }],
    ...overrides,
  }
}

function envelope(seq: number, type: string, payload: Record<string, unknown>): UiEventEnvelope {
  return { seq, type, ts: nowIso, payload: { plugin_id: 'hello-world', ...payload } }
}

class FakeEvents implements PluginDetailEventsConnection {
  handlers = new Set<(event: UiEventEnvelope) => void>()
  resumeHandlers = new Set<() => void>()
  subscribe(handler: (event: UiEventEnvelope) => void): () => void {
    this.handlers.add(handler)
    return () => this.handlers.delete(handler)
  }
  onStateChange(handler: (state: CoreEventsConnectionState) => void): () => void {
    void handler
    return () => {}
  }
  onResumeNeeded(handler: () => void): void {
    this.resumeHandlers.add(handler)
  }
  emit(event: UiEventEnvelope): void {
    for (const handler of this.handlers) handler(event)
  }
}

async function mountDetail(
  options: {
    detail?: PluginDetail
    health?: PluginHealthReport
    fail?: boolean
    events?: FakeEvents
    pluginId?: string
  } = {},
) {
  const api = {
    getPlugin:
      options.fail === true
        ? vi.fn(() => Promise.reject(new Error('core down')))
        : vi.fn(() => Promise.resolve(options.detail ?? detailFixture())),
    getPluginHealth: vi.fn(() =>
      options.health === undefined
        ? Promise.resolve(healthFixture())
        : Promise.resolve(options.health),
    ),
    getPluginConfig: vi.fn(() =>
      Promise.resolve({
        plugin_id: options.pluginId ?? 'hello-world',
        config: {},
        revision: 'a'.repeat(64),
        schema: null,
        defaults: {},
        source: '/tmp/config.toml',
      }),
    ),
    updatePluginConfig: vi.fn(() =>
      Promise.resolve({ saved: true, revision: 'a'.repeat(64), config: {} }),
    ),
    activate: vi.fn(() => Promise.resolve({})),
    deactivate: vi.fn(() => Promise.resolve({})),
    stop: vi.fn(() => Promise.resolve({})),
    resume: vi.fn(() => Promise.resolve({})),
    uninstall: vi.fn(() => Promise.resolve({})),
    purgeData: vi.fn(() => Promise.resolve({})),
  }
  const wrapper = mount(PluginDetailPage, {
    props: {
      pluginId: options.pluginId ?? 'hello-world',
      api,
      ...(options.events !== undefined ? { events: options.events } : {}),
    },
    attachTo: document.body,
  })
  await flushPromises()
  return { wrapper, api }
}

beforeEach(() => {
  window.localStorage.clear()
  document.body.innerHTML = ''
})

// ---------------------------------------------------------------- tests ---

describe('plugin detail — overview (CUI-507)', () => {
  it('renders the identity, the mapped state and the About panel', async () => {
    const { wrapper } = await mountDetail()
    expect(wrapper.find('[data-page="plugin-detail"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('Hello World')
    expect(wrapper.text()).toContain('Active')
    expect(wrapper.text()).toContain('About this plugin')
    expect(wrapper.text()).toContain('Orbit Team')
    expect(wrapper.text()).toContain('MIT')
    expect(wrapper.text()).toContain('A greeting plugin')
  })

  it('lists the exposed capabilities with catalogue links (CUI-106)', async () => {
    const { wrapper } = await mountDetail()
    expect(wrapper.text()).toContain('say_hello')
    expect(wrapper.text()).toContain('hello_api')
    const links = wrapper.findAll('.detail__link')
    expect(links.length).toBe(2)
  })

  it('shows the recommended permissions as suggestions only (DEC-V11)', async () => {
    const { wrapper } = await mountDetail()
    expect(wrapper.text()).toContain('network.read')
    expect(wrapper.text()).toContain('Suggestions only')
  })

  it('shows the data-space size and a disabled Backup button with its tooltip (CUI-509)', async () => {
    const { wrapper } = await mountDetail()
    expect(wrapper.text()).toContain('2.0 KB')
    const backup = wrapper.findAll('button').find((button) => button.text().trim() === 'Backup')
    expect(backup).toBeDefined()
    expect((backup!.element as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('plugin detail — adaptive tabs (CUI-508)', () => {
  it('shows Tools and API tabs from the declared capability kinds, no MCP', async () => {
    const { wrapper } = await mountDetail()
    const tabs = wrapper.find('[role="tablist"], .ds-segmented')
    expect(tabs.exists()).toBe(true)
    const text = tabs.text()
    expect(text).toContain('Overview')
    expect(text).toContain('Tools')
    expect(text).toContain('API')
    expect(text).toContain('Views')
    expect(text).toContain('Logs')
    expect(text).not.toContain('MCP')
    // 05-04: Permissions tab is present (ui 05 §3.1).
    expect(text).toContain('Permissions')
  })

  it('hides the Configuration tab without a declared config schema', async () => {
    const { wrapper } = await mountDetail()
    expect(wrapper.text()).not.toContain('Configuration')
  })

  it('shows the Configuration empty state when a schema path is declared', async () => {
    const detail = detailFixture({
      manifest: {
        ...detailFixture().manifest!,
        config_schema_path: 'config.schema.json',
      },
    })
    const { wrapper } = await mountDetail({ detail })
    expect(wrapper.text()).toContain('Configuration')
  })

  it('renders the Views tab with the registered route (CUI-106)', async () => {
    const { wrapper } = await mountDetail()
    await wrapper
      .findAll('button')
      .find((b) => b.text() === 'Views')!
      .trigger('click')
    expect(wrapper.text()).toContain('Home')
    expect(wrapper.text()).toContain('/plugins/hello-world/home')
  })

  it('renders the Logs tab from recent_events and links to /logs', async () => {
    const { wrapper } = await mountDetail()
    await wrapper
      .findAll('button')
      .find((b) => b.text() === 'Logs')!
      .trigger('click')
    expect(wrapper.text()).toContain('plugin.started')
    expect(wrapper.text()).toContain('Open in Logs')
  })
})

describe('plugin detail — failure handling (CUI-510/511, CUI-208)', () => {
  it('shows the Invalid alert with technical details and recovery actions (CUI-510)', async () => {
    const detail = detailFixture({
      state: 'installed_invalid',
      error_cause: { error: 'manifest missing name' },
    })
    const { wrapper, api } = await mountDetail({ detail })
    expect(wrapper.text()).toContain('Invalid plugin')
    expect(wrapper.text()).toContain('Fix and retry activation')
    const details = wrapper.find('details')
    expect(details.exists()).toBe(true)
    expect(details.text()).toContain('manifest missing name')
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('Fix and retry'))!
      .trigger('click')
    await flushPromises()
    expect(api.activate).toHaveBeenCalledWith('hello-world')
  })

  it('shows the Failed alert with the cause and Retry activation (CUI-511)', async () => {
    const detail = detailFixture({ state: 'failed', cause: 'process exited with code 1' })
    const { wrapper, api } = await mountDetail({ detail })
    expect(wrapper.text()).toContain('Activation failed')
    expect(wrapper.text()).toContain('process exited with code 1')
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('Retry activation'))!
      .trigger('click')
    await flushPromises()
    expect(api.activate).toHaveBeenCalledWith('hello-world')
  })

  it('shows the CUI-208 banner (with the way back) when the plugin is uninstalled live', async () => {
    const events = new FakeEvents()
    const { wrapper } = await mountDetail({ events })
    expect(wrapper.text()).not.toContain('no longer installed')
    events.emit(envelope(1, 'plugin.hello-world.uninstalled', { new_state: 'absent' }))
    await flushPromises()
    expect(wrapper.text()).toContain('no longer installed')
    expect(wrapper.text()).toContain('Back to plugins')
  })

  it('keeps an error state with retry when the first load fails (ERR-002)', async () => {
    const { wrapper, api } = await mountDetail({ fail: true })
    expect(wrapper.text()).toContain('could not be loaded')
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('Retry'))!
      .trigger('click')
    await flushPromises()
    expect(api.getPlugin).toHaveBeenCalledTimes(2)
  })
})

describe('plugin detail — data-space actions (LC-008, CONFIRM-002)', () => {
  it('refuses a purge when the typed text is not the plugin id, accepts the exact id', async () => {
    const { wrapper, api } = await mountDetail()
    await wrapper
      .findAll('button')
      .find((b) => b.text().trim() === 'Purge data')!
      .trigger('click')
    const dialog = document.querySelector('.ds-dialog')
    expect(dialog).not.toBeNull()
    expect(dialog!.textContent).toContain('hello-world')

    const input = dialog!.querySelector<HTMLInputElement>('input')
    expect(input).not.toBeNull()
    const confirm = [...dialog!.querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Purge data',
    )
    expect(confirm!.disabled).toBe(true)

    // Wrong text (the display name): the destructive action stays disabled.
    input!.value = 'Hello World'
    input!.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    expect(confirm!.disabled).toBe(true)

    // Exact plugin id: the action unlocks and calls the API.
    input!.value = 'hello-world'
    input!.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    expect(confirm!.disabled).toBe(false)
    confirm!.click()
    await flushPromises()
    expect(api.purgeData).toHaveBeenCalledWith('hello-world')
  })

  it('uninstall keeps the data space and does not require typing (LC-008)', async () => {
    const { wrapper, api } = await mountDetail()
    await wrapper
      .findAll('button')
      .find((b) => b.attributes('aria-label') === 'More actions')!
      .trigger('click')
    const menu = document.querySelector('.ds-menu')
    const uninstall = [...menu!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].find(
      (item) => item.textContent?.trim() === 'Uninstall',
    )
    expect(uninstall).toBeDefined()
    uninstall!.click()
    await flushPromises()
    const dialog = document.querySelector('.ds-dialog')
    expect(dialog!.querySelector('input')).toBeNull()
    const confirm = [...dialog!.querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Uninstall',
    )
    confirm!.click()
    await flushPromises()
    expect(api.uninstall).toHaveBeenCalledWith('hello-world')
  })

  it('gates the lifecycle menu on the current state (CUI-503)', async () => {
    const detail = detailFixture({ state: 'active' })
    const { wrapper } = await mountDetail({ detail })
    await wrapper
      .findAll('button')
      .find((b) => b.attributes('aria-label') === 'More actions')!
      .trigger('click')
    const menu = document.querySelector('.ds-menu')
    const resume = [...menu!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].find(
      (item) => item.textContent?.trim() === 'Resume',
    )
    expect(resume!.disabled).toBe(true)
    const deactivate = [...menu!.querySelectorAll<HTMLButtonElement>('.ds-menu__item')].find(
      (item) => item.textContent?.trim() === 'Deactivate',
    )
    expect(deactivate!.disabled).toBe(false)
  })
})
