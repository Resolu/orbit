import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import SettingsPage from '@/components/settings/SettingsPage.vue'
import { resetCoreRuntime } from '@/services/api-base'
import { AUTH_TOKEN_STORAGE_KEY, resetAuthToken } from '@/services/auth-token'

const navigate = vi.fn()
const setPath = vi.fn()
const toastShow = vi.fn()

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
  useRouterStore: () => ({ navigate, setPath, setGuard: () => () => {} }),
}))
vi.mock('@/stores/toasts', () => ({ useToastStore: () => ({ show: toastShow }) }))

const SNAPSHOT = {
  config: {
    schema_version: 1,
    server: { host: '127.0.0.1', port: 8420 },
    plugins: { auto_activate: true, stop_timeout_seconds: 20, overrides: {} },
    events: { subscriber_buffer: 1000 },
    logs: { level: 'info', retention_days: 14 },
  },
  defaults: {
    schema_version: 1,
    server: { host: '127.0.0.1', port: 8420 },
    plugins: { auto_activate: true, stop_timeout_seconds: 20, overrides: {} },
    events: { subscriber_buffer: 1000 },
    logs: { level: 'info', retention_days: 14 },
  },
  config_path: '/tmp/orbit/config/orbit.toml',
  schema_version: 1,
  restart_required_fields: [],
}

async function mountConnection() {
  const wrapper = mount(SettingsPage, { props: { category: 'connection' } })
  await flushPromises()
  return wrapper
}

function buttonWithText(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((node) => node.text() === text)
}

describe('Settings > Connection (OQ-05 / DEC-V23)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    setActivePinia(createPinia())
    resetCoreRuntime()
    resetAuthToken()
    navigate.mockReset()
    setPath.mockReset()
    toastShow.mockReset()
    api.getConfiguration.mockReset().mockResolvedValue(SNAPSHOT)
    api.getSystemInfo.mockReset().mockResolvedValue({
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
    })
  })

  afterEach(() => {
    window.localStorage.clear()
    resetCoreRuntime()
    resetAuthToken()
  })

  it('is reachable even when the Core refuses the configuration (401)', async () => {
    api.getConfiguration.mockRejectedValue(new Error('Missing or invalid token.'))
    const wrapper = await mountConnection()

    expect(wrapper.find('[data-section="connection"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('Connection')
    expect(wrapper.text()).toContain('Not configured')
    // The error state of the rest of the page is not shown over the form.
    expect(wrapper.text()).not.toContain('The configuration could not be loaded')
  })

  it('saves a trimmed token, shows the status and retries the Core load', async () => {
    const wrapper = await mountConnection()
    const input = wrapper.find('[data-setting="auth.loopback-token"] input')
    expect((input.element as HTMLInputElement).type).toBe('password')

    await input.setValue('  secret-token  ')
    await buttonWithText(wrapper, 'Save token')!.trigger('click')
    await flushPromises()

    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBe('secret-token')
    expect(wrapper.text()).toContain('Configured')
    expect(wrapper.text()).toContain('Token stored in this browser.')
    expect(toastShow).toHaveBeenCalled()
    expect(api.getConfiguration).toHaveBeenCalledTimes(2)
  })

  it('keeps the save disabled for an empty token', async () => {
    const wrapper = await mountConnection()
    await wrapper.find('[data-setting="auth.loopback-token"] input').setValue('   ')
    expect(buttonWithText(wrapper, 'Save token')!.attributes('disabled')).toBeDefined()
  })

  it('clears the token only after confirmation (CONFIRM-001)', async () => {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, 'secret-token')
    resetAuthToken()
    const wrapper = await mountConnection()

    await buttonWithText(wrapper, 'Clear token')!.trigger('click')
    await flushPromises()
    const dialog = wrapper.find('[role="dialog"]')
    expect(dialog.exists()).toBe(true)
    expect(dialog.text()).toContain('Clear the loopback token?')

    // Cancel keeps the token.
    await dialog.findAll('button').find((node) => node.text() === 'Cancel')!.trigger('click')
    await flushPromises()
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBe('secret-token')

    // Confirm removes it.
    await buttonWithText(wrapper, 'Clear token')!.trigger('click')
    await flushPromises()
    await wrapper
      .find('[role="dialog"]')
      .findAll('button')
      .find((node) => node.text() === 'Clear token')!
      .trigger('click')
    await flushPromises()
    expect(window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)).toBeNull()
    expect(wrapper.text()).toContain('Not configured')
  })
})
