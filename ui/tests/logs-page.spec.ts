import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import LogsPage from '@/components/logs/LogsPage.vue'

const navigate = vi.fn()
const toastShow = vi.fn()

const api = {
  listLogs: vi.fn(),
  listLogSources: vi.fn(),
}

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    listLogs = api.listLogs
    listLogSources = api.listLogSources
  },
  CoreApiError: class CoreApiError extends Error {},
}))

vi.mock('@/stores/router', () => ({ useRouterStore: () => ({ navigate }) }))
vi.mock('@/stores/toasts', () => ({ useToastStore: () => ({ show: toastShow }) }))

function logResponse() {
  return {
    items: [
      {
        id: 'l1',
        ts: '2026-12-07T10:00:00.000Z',
        level: 'error',
        logger: 'orbit.plugins.demo-plugin.worker',
        source: 'plugins',
        plugin_id: 'demo-plugin',
        message: 'Plugin failed token=secret-value',
        correlation: { request_id: 'req_1', invocation_id: 'inv_1' },
        fields: { plugin_id: 'demo-plugin', token: 'secret-value', attempt: 2 },
        exception: 'Traceback: boom',
      },
      {
        id: 'l2',
        ts: '2026-12-07T09:59:00.000Z',
        level: 'info',
        logger: 'orbit.core.http',
        source: 'core',
        plugin_id: null,
        message: 'Core started',
        correlation: { request_id: 'req_2' },
        fields: { component: 'http' },
        exception: null,
      },
    ],
    total: 2,
    truncated: false,
    sources: ['core', 'demo-plugin'],
    retention_days: 14,
  }
}

async function clickComboboxOption(wrapper: ReturnType<typeof mount>, label: string, option: string) {
  const triggers = wrapper.findAll('button[role="combobox"]')
  const trigger = triggers.find((b) => (b.attributes('aria-label') ?? '').includes(label))
    ?? triggers.find((b) => b.text().includes(label))
    ?? triggers[1] // fallback: second is Source in this page
  expect(trigger).toBeTruthy()
  await trigger!.trigger('click')
  await flushPromises()
  const options = Array.from(document.body.querySelectorAll('[role="option"]'))
  const match = options.find((o) => (o.textContent ?? '').toLowerCase().includes(option.toLowerCase()))
  expect(match).toBeTruthy()
  ;(match as HTMLElement).dispatchEvent(new MouseEvent('click', { bubbles: true }))
  await flushPromises()
  await flushPromises()
}

describe('LogsPage (04-10)', () => {
  beforeEach(() => {
    navigate.mockReset()
    toastShow.mockReset()
    api.listLogs.mockReset().mockResolvedValue(logResponse())
    api.listLogSources.mockReset().mockResolvedValue({ sources: ['core', 'demo-plugin'], plugins: ['demo-plugin'] })
    vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:1'), revokeObjectURL: vi.fn() })
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } })
  })

  afterEach(() => {
    document.body.innerHTML = ''
    vi.unstubAllGlobals()
  })

  it('renders logs, shows audit link, masks secrets and opens detail', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()

    expect(wrapper.text()).toContain('Logs')
    expect(wrapper.text()).toContain('Open audit log')
    expect(wrapper.text()).toContain('Core started')
    expect(wrapper.text()).toContain('Plugin failed')
    // masked in rendered log message
    expect(wrapper.text()).not.toContain('secret-value')

    // open detail
    const row = wrapper.findAll('.ds-log__line').find((l) => l.text().includes('Plugin failed'))
    expect(row).toBeTruthy()
    await row!.trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('Log entry')
    expect(document.body.textContent).toContain('Request ID')
    expect(document.body.textContent).toContain('req_1')
    expect(document.body.textContent).toContain('Invocation ID')
    expect(document.body.textContent).toContain('inv_1')
    expect(document.body.textContent).toContain('masked — value not logged')
    expect(document.body.textContent).not.toContain('secret-value')
    expect(document.body.textContent).toContain('Traceback: boom')

    // copy entry
    const copy = Array.from(document.body.querySelectorAll('button')).find((b) => b.textContent?.includes('Copy entry (JSON)'))
    expect(copy).toBeTruthy()
    copy!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    expect(vi.mocked(navigator.clipboard.writeText).mock.calls.length).toBe(1)
    const copied = vi.mocked(navigator.clipboard.writeText).mock.calls[0]![0]
    expect(copied).not.toContain('secret-value')
    wrapper.unmount()
  })

  it('filters by level/source and search', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()

    // search
    const input = wrapper.find('input[type="search"]')
    await input.setValue('Core started')
    await flushPromises()
    expect(wrapper.text()).toContain('Core started')
    expect(wrapper.text()).not.toContain('Plugin failed')

    await input.setValue('')
    await flushPromises()

    // source filter to core
    await clickComboboxOption(wrapper, 'Source', 'Core')
    expect(wrapper.text()).toContain('Core started')
    expect(wrapper.text()).not.toContain('Plugin failed')
    wrapper.unmount()
  })

  it('shows empty filtered state with reset', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()
    const input = wrapper.find('input[type="search"]')
    await input.setValue('nope-nope')
    await flushPromises()
    expect(wrapper.text()).toContain('No log entries match the current filters')
    const reset = wrapper.findAll('button').find((b) => b.text().includes('Reset filters'))
    expect(reset).toBeTruthy()
    await reset!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Core started')
    wrapper.unmount()
  })

  it('shows empty initial state', async () => {
    api.listLogs.mockResolvedValueOnce({ items: [], total: 0, truncated: false, sources: ['core'], retention_days: 14 })
    const wrapper = mount(LogsPage)
    await flushPromises(); await flushPromises()
    expect(wrapper.text()).toContain('No log entries yet')
    wrapper.unmount()
  })

  it('shows error state and retries', async () => {
    api.listLogs.mockRejectedValueOnce(new Error('boom'))
    const wrapper = mount(LogsPage)
    await flushPromises(); await flushPromises()
    expect(wrapper.text()).toContain('Logs could not be loaded')
    api.listLogs.mockResolvedValueOnce(logResponse())
    const retry = wrapper.findAll('button').find((b) => b.text().includes('Retry'))
    await retry!.trigger('click')
    await flushPromises(); await flushPromises()
    expect(wrapper.text()).toContain('Core started')
    wrapper.unmount()
  })

  it('exports JSONL and TXT', async () => {
    const click = vi.fn()
    const origCreate = document.createElement.bind(document)
    vi.spyOn(document, 'createElement').mockImplementation((tag: string) => {
      const el = origCreate(tag)
      if (tag === 'a') (el as HTMLAnchorElement).click = click as unknown as () => void
      return el
    })
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()
    const exportBtn = wrapper.findAll('button').find((b) => b.text().includes('Export'))
    expect(exportBtn).toBeTruthy()
    await exportBtn!.trigger('click')
    await flushPromises()
    const items = Array.from(document.body.querySelectorAll('[role="menuitem"], button')).filter((b) => b.textContent?.includes('Export JSONL'))
    expect(items.length).toBeGreaterThan(0)
    ;(items[0] as HTMLElement).click()
    await flushPromises()
    expect(click).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('shows the loading state before the first payload', async () => {
    let resolveLogs: (value: unknown) => void = () => {}
    api.listLogs.mockReset().mockReturnValue(new Promise((resolve) => { resolveLogs = resolve }))
    const wrapper = mount(LogsPage)
    await flushPromises()
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true)
    resolveLogs(logResponse())
    await flushPromises(); await flushPromises()
    expect(wrapper.text()).toContain('Core started')
    wrapper.unmount()
  })

  it('filters by level', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()
    await clickComboboxOption(wrapper, 'Level', 'error')
    expect(wrapper.text()).toContain('Plugin failed')
    expect(wrapper.text()).not.toContain('Core started')
    wrapper.unmount()
  })

  it('filters by correlation id from the detail panel', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()
    const row = wrapper.findAll('.ds-log__line').find((l) => l.text().includes('Plugin failed'))
    await row!.trigger('click')
    await flushPromises()
    const link = Array.from(document.body.querySelectorAll('button')).find((b) => b.textContent?.includes('req_1')) as HTMLElement | undefined
    expect(link).toBeTruthy()
    link!.click()
    await flushPromises()
    expect((wrapper.find('input[type="search"]').element as HTMLInputElement).value).toBe('req_1')
    wrapper.unmount()
  })

  it('pauses the live view, counts pending entries and replays on resume', async () => {
    vi.useFakeTimers()
    try {
      const wrapper = mount(LogsPage, { attachTo: document.body })
      await flushPromises(); await flushPromises()
      const pause = wrapper.findAll('button').find((b) => b.text().includes('Pause'))
      expect(pause).toBeTruthy()
      await pause!.trigger('click')
      await flushPromises()

      api.listLogs.mockResolvedValueOnce({
        items: [
          {
            id: 'l3',
            ts: '2026-12-07T10:01:00.000Z',
            level: 'info',
            logger: 'orbit.core.http',
            source: 'core',
            plugin_id: null,
            message: 'Fresh line',
            correlation: {},
            fields: {},
            exception: null,
          },
        ],
        total: 3,
        truncated: false,
        sources: ['core'],
        retention_days: 14,
      })
      await vi.advanceTimersByTimeAsync(2000)
      await flushPromises()
      expect(wrapper.text()).toContain('1 pending')
      expect(wrapper.text()).not.toContain('Fresh line')

      const resume = wrapper.findAll('button').find((b) => b.text().includes('Resume follow'))
      await resume!.trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('Fresh line')
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('navigates to audit and plugin', async () => {
    const wrapper = mount(LogsPage, { attachTo: document.body })
    await flushPromises(); await flushPromises()
    const audit = wrapper.findAll('button').find((b) => b.text().includes('Open audit log'))
    await audit!.trigger('click')
    expect(navigate).toHaveBeenCalledWith('/permissions?tab=audit')

    const row = wrapper.findAll('.ds-log__line').find((l) => l.text().includes('Plugin failed'))
    await row!.trigger('click')
    await flushPromises()
    const pluginBtn = Array.from(document.body.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'demo-plugin')
    expect(pluginBtn).toBeTruthy()
    pluginBtn!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    expect(navigate).toHaveBeenCalledWith('/plugins/demo-plugin')
    wrapper.unmount()
  })
})
