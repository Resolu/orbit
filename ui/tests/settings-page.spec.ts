import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import SettingsPage from '@/components/settings/SettingsPage.vue'
import { readUiPreferences } from '@/services/ui-preferences'
import { useSettingsStore } from '@/stores/settings'
import { useShellStore } from '@/stores/shell'

const navigate = vi.fn()
const setPath = vi.fn()
const toastShow = vi.fn()
let registeredGuard: ((next: string) => boolean) | null = null
const setGuard = vi.fn((guard: ((next: string) => boolean) | null) => {
  registeredGuard = guard
  return () => {
    if (registeredGuard === guard) registeredGuard = null
  }
})

const api = {
  getConfiguration: vi.fn(),
  updateConfiguration: vi.fn(),
  getSystemInfo: vi.fn(),
  restartCore: vi.fn(),
  checkUpdates: vi.fn(),
}

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    getConfiguration = api.getConfiguration
    updateConfiguration = api.updateConfiguration
    getSystemInfo = api.getSystemInfo
    restartCore = api.restartCore
    checkUpdates = api.checkUpdates
  },
  CoreApiError: class CoreApiError extends Error {
    code = 'INTERNAL'
    requestId = null
  },
}))

vi.mock('@/stores/router', () => ({
  useRouterStore: () => ({ navigate, setPath, setGuard }),
}))
vi.mock('@/stores/toasts', () => ({ useToastStore: () => ({ show: toastShow }) }))

const CONFIG = {
  schema_version: 1,
  server: { host: '127.0.0.1', port: 8420 },
  plugins: { auto_activate: true, stop_timeout_seconds: 20, overrides: {} },
  events: { subscriber_buffer: 1000 },
  logs: { level: 'info', retention_days: 14 },
}

const SNAPSHOT = {
  config: CONFIG,
  defaults: {
    schema_version: 1,
    server: { host: '127.0.0.1', port: 8420 },
    plugins: { auto_activate: true, stop_timeout_seconds: 20, overrides: {} },
    events: { subscriber_buffer: 1000 },
    logs: { level: 'info', retention_days: 14 },
  },
  config_path: '/tmp/orbit/config/orbit.toml',
  schema_version: 1,
  restart_required_fields: ['server.host', 'server.port'],
}

const SYSTEM_INFO = {
  core_version: '0.1.0',
  sdk_version: '1.0.0',
  python_version: '3.12.0',
  implementation: 'CPython',
  platform: 'Linux-6.0',
  architecture: 'x86_64',
  home: '/tmp/orbit',
  plugins_dir: '/tmp/orbit/plugins',
  config_path: '/tmp/orbit/config/orbit.toml',
  uptime_seconds: 65,
  restart_supported: true,
}

async function mountPage(category = 'general') {
  const wrapper = mount(SettingsPage, { props: { category } })
  await flushPromises()
  await flushPromises()
  return wrapper
}

function buttonWithText(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((node) => node.text() === text)
}

async function chooseOption(
  wrapper: ReturnType<typeof mount>,
  setting: string,
  label: string,
): Promise<void> {
  const root = wrapper.find(`[data-setting="${setting}"]`)
  await root.find('button[role="combobox"]').trigger('click')
  await flushPromises()
  const options = wrapper.findAll('[role="option"]')
  const match = options.find((option) => option.text().includes(label))
  expect(match).toBeTruthy()
  await match!.trigger('click')
  await flushPromises()
  await flushPromises()
}

describe('SettingsPage (04-11)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    setActivePinia(createPinia())
    navigate.mockReset()
    setPath.mockReset()
    setGuard.mockClear()
    registeredGuard = null
    toastShow.mockReset()
    api.getConfiguration.mockReset().mockResolvedValue(SNAPSHOT)
    api.updateConfiguration.mockReset().mockImplementation(async (config) => ({
      config,
      changed: ['server.port'],
      restart_required: true,
      restart_required_fields: ['server.port'],
      config_path: SNAPSHOT.config_path,
    }))
    api.getSystemInfo.mockReset().mockResolvedValue(SYSTEM_INFO)
    api.restartCore.mockReset().mockResolvedValue({
      accepted: true,
      mode: 'process-reexec',
      message: 'The Core will restart after a graceful shutdown.',
    })
    api.checkUpdates.mockReset().mockResolvedValue({
      checked: false,
      current_version: '0.1.0',
      latest_version: null,
      update_available: false,
      status: 'unavailable',
      message: 'Update checking is not available in this build.',
    })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('renders the ten categories and loads the effective configuration', async () => {
    const wrapper = await mountPage('general')

    const categories = wrapper.findAll('[data-category]')
    expect(categories).toHaveLength(10)
    expect(categories.map((node) => node.attributes('data-category'))).toContain('about')

    expect(api.getConfiguration).toHaveBeenCalledTimes(1)
    expect(api.getSystemInfo).toHaveBeenCalledTimes(1)
    const port = wrapper.find('[data-setting="server.port"] input')
    expect((port.element as HTMLInputElement).value).toBe('8420')
    expect(wrapper.text()).toContain('Affects the whole system')
    expect(wrapper.text()).toContain('documentation/architecture/15-configuration-and-storage.md')
    // The static restart-required field list is not a pending restart.
    expect(wrapper.text()).not.toContain('Restart required')
  })

  it('navigates between categories through the URL', async () => {
    const wrapper = await mountPage('general')

    await wrapper.find('[data-category="logs"]').trigger('click')
    expect(navigate).toHaveBeenCalledWith('/settings/logs')

    await wrapper.find('[data-category="about"]').trigger('click')
    expect(navigate).toHaveBeenCalledWith('/settings/about')
  })

  it.each(['0', '65536', 'abc'])(
    'blocks the save and shows an inline error for an invalid port (%s)',
    async (value) => {
      const wrapper = await mountPage('general')
      const port = wrapper.find('[data-setting="server.port"] input')
      await port.setValue(value)

      expect(wrapper.find('[data-setting="server.port"]').text()).toContain(
        'Enter a port between 1 and 65535.',
      )
      const save = buttonWithText(wrapper, 'Save changes')
      expect(save?.attributes('disabled')).toBeDefined()
      expect(api.updateConfiguration).not.toHaveBeenCalled()
    },
  )

  it('saves a valid port through the admin API and shows the restart requirement', async () => {
    const wrapper = await mountPage('general')
    const port = wrapper.find('[data-setting="server.port"] input')
    await port.setValue('9123')

    const save = buttonWithText(wrapper, 'Save changes')
    expect(save?.attributes('disabled')).toBeUndefined()
    await save!.trigger('click')
    await flushPromises()

    expect(api.updateConfiguration).toHaveBeenCalledTimes(1)
    expect(api.updateConfiguration.mock.calls[0]?.[0].server.port).toBe(9123)
    expect(toastShow).toHaveBeenCalledWith(
      expect.objectContaining({ level: 'success', title: 'Settings saved' }),
    )
    expect((wrapper.find('[data-setting="server.port"] input').element as HTMLInputElement).value).toBe(
      '9123',
    )
    expect(wrapper.text()).toContain('Restart required')
    expect(wrapper.text()).toContain('server.port')
  })

  it('persists and applies the interface preferences', async () => {
    const wrapper = await mountPage('interface')

    await chooseOption(wrapper, 'ui.density', 'Compact')
    const virtualization = wrapper.find('[data-setting="ui.virtualization"] button[role="switch"]')
    await virtualization.trigger('click')

    const save = buttonWithText(wrapper, 'Save changes')
    expect(save?.attributes('disabled')).toBeUndefined()
    await save!.trigger('click')
    await flushPromises()

    expect(readUiPreferences().density).toBe('compact')
    expect(readUiPreferences().virtualization).toBe(false)
    expect(window.localStorage.getItem('orbit.ui.density')).toBe('"compact"')
    expect(window.localStorage.getItem('orbit.ui.settings.virtualization')).toBe('false')
    expect(useShellStore().density).toBe('compact')
    expect(toastShow).toHaveBeenCalled()
  })

  it('persists the notification preferences', async () => {
    const wrapper = await mountPage('notifications')

    await wrapper.find('[data-setting="ui.toastsEnabled"] button[role="switch"]').trigger('click')
    await wrapper.find('[data-setting="ui.toastDurationSeconds"] input').setValue('8')
    await chooseOption(wrapper, 'ui.toastMinLevel', 'Warning and above')

    const save = buttonWithText(wrapper, 'Save changes')
    await save!.trigger('click')
    await flushPromises()

    const preferences = readUiPreferences()
    expect(preferences.toastsEnabled).toBe(false)
    expect(preferences.toastDurationSeconds).toBe(8)
    expect(preferences.toastMinLevel).toBe('warning')
    expect(window.localStorage.getItem('orbit.ui.settings.toasts.duration-seconds')).toBe('8')
  })

  it('guards an unsaved category change and keeps the section on cancel', async () => {
    const wrapper = await mountPage('general')
    await wrapper.find('[data-setting="server.port"] input').setValue('9000')

    await wrapper.find('[data-category="logs"]').trigger('click')
    await flushPromises()
    const dialog = wrapper.find('[role="dialog"]')
    expect(dialog.exists()).toBe(true)
    expect(dialog.text()).toContain('Discard unsaved changes?')

    await buttonWithText(wrapper, 'Keep editing')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(navigate).not.toHaveBeenCalled()

    await wrapper.find('[data-category="logs"]').trigger('click')
    await flushPromises()
    await buttonWithText(wrapper, 'Discard and leave')!.trigger('click')
    await flushPromises()
    expect(navigate).toHaveBeenCalledWith('/settings/logs')
    expect(useSettingsStore().isDirty).toBe(false)
  })

  it('shows an error state and retries the load', async () => {
    api.getConfiguration.mockRejectedValueOnce(new Error('network down'))
    const wrapper = await mountPage('general')

    expect(wrapper.text()).toContain('The configuration could not be loaded')
    expect(wrapper.text()).toContain('network down')

    await buttonWithText(wrapper, 'Retry')!.trigger('click')
    await flushPromises()
    await flushPromises()

    expect(api.getConfiguration).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-setting="server.port"] input').exists()).toBe(true)
  })

  it('confirms the restart before calling the Core action', async () => {
    const wrapper = await mountPage('system')

    expect(wrapper.text()).toContain('0.1.0')
    await buttonWithText(wrapper, 'Restart Orbit')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true)

    await buttonWithText(wrapper, 'Cancel')!.trigger('click')
    await flushPromises()
    expect(api.restartCore).not.toHaveBeenCalled()

    await buttonWithText(wrapper, 'Restart Orbit')!.trigger('click')
    await flushPromises()
    const dialog = wrapper.find('[role="dialog"]')
    const input = dialog.find('input')
    await input.setValue('RESTART')
    const confirm = dialog
      .findAll('button')
      .find((node) => node.text() === 'Restart Orbit')
    await confirm!.trigger('click')
    await flushPromises()

    expect(api.restartCore).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Restart in progress')
  })

  it('reports the honest unavailable update status', async () => {
    const wrapper = await mountPage('system')

    await buttonWithText(wrapper, 'Check for updates')!.trigger('click')
    await flushPromises()

    expect(api.checkUpdates).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Update checking is not available in this build.')
  })

  it('shows the loading skeleton while the configuration is fetched', async () => {
    let resolveLoad: (value: typeof SNAPSHOT) => void = () => {}
    api.getConfiguration.mockReturnValueOnce(
      new Promise<typeof SNAPSHOT>((resolve) => {
        resolveLoad = resolve
      }),
    )
    const wrapper = mount(SettingsPage, { props: { category: 'general' } })
    await flushPromises()

    expect(wrapper.find('.settings__loading').exists()).toBe(true)
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true)

    resolveLoad(SNAPSHOT)
    await flushPromises()
    await flushPromises()

    expect(wrapper.find('.settings__loading').exists()).toBe(false)
    expect(wrapper.find('[data-setting="server.port"] input').exists()).toBe(true)
  })

  it('shows an explicit error and keeps the draft when the save fails', async () => {
    api.updateConfiguration.mockRejectedValueOnce(new Error('config write failed'))
    const wrapper = await mountPage('general')
    await wrapper.find('[data-setting="server.port"] input').setValue('9123')

    await buttonWithText(wrapper, 'Save changes')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('config write failed')
    expect(toastShow).not.toHaveBeenCalled()
    expect((wrapper.find('[data-setting="server.port"] input').element as HTMLInputElement).value).toBe(
      '9123',
    )
  })

  it('resets the draft through a confirmation dialog', async () => {
    const wrapper = await mountPage('general')
    await wrapper.find('[data-setting="server.port"] input').setValue('9123')

    await buttonWithText(wrapper, 'Reset changes')!.trigger('click')
    await flushPromises()
    const dialog = wrapper.find('[role="dialog"]')
    expect(dialog.exists()).toBe(true)
    const confirm = dialog.findAll('button').find((node) => node.text() === 'Reset')
    await confirm!.trigger('click')
    await flushPromises()

    expect((wrapper.find('[data-setting="server.port"] input').element as HTMLInputElement).value).toBe(
      '8420',
    )
    expect(useSettingsStore().isDirty).toBe(false)
  })

  it('asks before leaving a category with an inline-invalid value', async () => {
    const wrapper = await mountPage('general')
    await wrapper.find('[data-setting="server.port"] input').setValue('0')

    await wrapper.find('[data-category="logs"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[role="dialog"]').text()).toContain('Discard unsaved changes?')
  })

  it('guards leaving the whole settings page with unsaved work', async () => {
    const wrapper = await mountPage('general')
    await wrapper.find('[data-setting="server.port"] input').setValue('9123')

    expect(registeredGuard).not.toBeNull()
    expect(registeredGuard!('/dashboard')).toBe(false)
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').text()).toContain('Discard unsaved changes?')

    await buttonWithText(wrapper, 'Discard and leave')!.trigger('click')
    await flushPromises()

    expect(navigate).toHaveBeenCalledWith('/dashboard')
    expect(useSettingsStore().isDirty).toBe(false)
  })

  it('handles an unknown category with a way back', async () => {
    const wrapper = await mountPage('nope')

    expect(wrapper.text()).toContain('Unknown settings category')
    const back = buttonWithText(wrapper, 'Go to General')
    await back!.trigger('click')

    expect(navigate).toHaveBeenCalledWith('/settings/general')
  })

  it('disables the restart action when the Core does not support it', async () => {
    api.getSystemInfo.mockResolvedValueOnce({ ...SYSTEM_INFO, restart_supported: false })
    const wrapper = await mountPage('system')

    const restart = buttonWithText(wrapper, 'Restart Orbit')
    expect(restart?.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Restart is not available in this embedding')
  })

  it.each([
    ['plugins', 'Plugin management'],
    ['logs', 'Maximum log size is not exposed'],
    ['storage', '/tmp/orbit/plugins'],
    ['interface', 'No theme control in v1'],
    ['notifications', 'Critical errors are never suppressed'],
    ['monitoring', 'Not configurable in v1'],
    ['system', 'Uptime'],
    ['about', 'Not specified in this repository'],
  ])('renders the %s category content', async (category, expected) => {
    const wrapper = await mountPage(category)

    expect(wrapper.find(`[data-section="${category}"]`).exists()).toBe(true)
    expect(wrapper.text()).toContain(expected)
  })
})
