/**
 * Prompt 04-06 — install-plugin dialog tests (§8, CUI-505/506, SEC-005).
 *
 * Covered scenarios: the SEC-005 report is shown **before** acceptance with
 * packages, capabilities, tools and recommended permissions (suggestions
 * only), a blocked report (invalid manifest or RT-005 conflict) disables
 * the Install button, the scanning state is announced (INSTALL-002), and a
 * successful installation closes the dialog and notifies the parent page.
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import InstallPluginDialog from '@/components/plugins/InstallPluginDialog.vue'
import type { InstallPreflightReport } from '@/types/core-api'

function reportFixture(overrides: Partial<InstallPreflightReport> = {}): InstallPreflightReport {
  return {
    plugin_id: 'hello-world',
    name: 'Hello World',
    version: '1.0.0',
    description: 'A greeting plugin',
    author: 'Orbit Team',
    license: 'MIT',
    execution_mode: 'inprocess',
    sha256: 'abc123',
    packages: [{ name: 'requests', version: '2.31.0', optional: false }],
    recommended_permissions: ['network.read'],
    recommended_tools: ['http'],
    tools: ['say_hello'],
    capabilities: ['tool:say_hello'],
    manifest_valid: true,
    manifest_issues: [],
    dependencies_ok: true,
    dependency_conflicts: [],
    packages_checked: [],
    dependency_warning: '',
    blocking: false,
    blocked_reason: '',
    ...overrides,
  }
}

function makeFile(): File {
  return new File(['zip-bytes'], 'hello-world.zip', { type: 'application/zip' })
}

function mountDialog(api: {
  installPreflight: ReturnType<typeof vi.fn>
  installArchive: ReturnType<typeof vi.fn>
}) {
  return mount(InstallPluginDialog, {
    props: { open: true, api },
    attachTo: document.body,
  })
}

function dialogElement(): HTMLElement {
  return document.querySelector('.ds-dialog')!
}

beforeEach(() => {
  document.body.innerHTML = ''
})

async function selectArchive(
  wrapper: ReturnType<typeof mount>,
  api: { installPreflight: ReturnType<typeof vi.fn> },
  report: InstallPreflightReport,
): Promise<void> {
  const input = wrapper.find('input[type="file"]')
  Object.defineProperty(input.element, 'files', { value: [makeFile()], configurable: true })
  api.installPreflight.mockResolvedValue(report)
  await input.trigger('change')
  await flushPromises()
}

describe('install dialog — report before acceptance (CUI-505)', () => {
  it('shows the scanning state then the report sections', async () => {
    let resolveReport: (value: InstallPreflightReport) => void = () => {}
    const api = {
      installPreflight: vi.fn(
        () =>
          new Promise<InstallPreflightReport>((resolve) => {
            resolveReport = resolve
          }),
      ),
      installArchive: vi.fn(),
    }
    const wrapper = mountDialog(api)
    const input = wrapper.find('input[type="file"]')
    Object.defineProperty(input.element, 'files', { value: [makeFile()], configurable: true })
    await input.trigger('change')
    await flushPromises()
    // INSTALL-002: the busy state is visible while scanning.
    expect(document.querySelector('.ds-progress')).not.toBeNull()
    expect(wrapper.text()).not.toContain('Choose a file')
    resolveReport(reportFixture())
    await flushPromises()
    expect(wrapper.text()).toContain('Nothing is installed yet')
    expect(wrapper.text()).toContain('requests')
    expect(wrapper.text()).toContain('say_hello')
    expect(wrapper.text()).toContain('network.read')
    expect(wrapper.text()).toContain('Suggestions only')
  })

  it('enables Install on a clean report and calls the API once accepted', async () => {
    const api = {
      installPreflight: vi.fn(),
      installArchive: vi.fn(() =>
        Promise.resolve({
          plugin_id: 'hello-world',
          state: 'active',
          activated: true,
          message: 'ok',
        }),
      ),
    }
    const wrapper = mountDialog(api)
    await selectArchive(wrapper, api, reportFixture())
    const install = [...dialogElement().querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Install',
    )
    expect(install).toBeDefined()
    expect(install!.disabled).toBe(false)
    install!.click()
    await flushPromises()
    expect(api.installArchive).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('installed')).toHaveLength(1)
  })

  it('disables Install on a blocked report (RT-005) and shows the reason', async () => {
    const api = { installPreflight: vi.fn(), installArchive: vi.fn() }
    const wrapper = mountDialog(api)
    await selectArchive(
      wrapper,
      api,
      reportFixture({
        blocking: true,
        blocked_reason: 'orbit-sdk>=2,<3 required',
        dependencies_ok: false,
        dependency_conflicts: ['orbit-sdk>=2,<3 required'],
      }),
    )
    expect(wrapper.text()).toContain('Installation blocked')
    expect(wrapper.text()).toContain('orbit-sdk>=2,<3 required')
    const install = [...dialogElement().querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Install',
    )
    expect(install!.disabled).toBe(true)
    expect(api.installArchive).not.toHaveBeenCalled()
  })

  it('disables Install on an invalid manifest and lists the issues', async () => {
    const api = { installPreflight: vi.fn(), installArchive: vi.fn() }
    const wrapper = mountDialog(api)
    await selectArchive(
      wrapper,
      api,
      reportFixture({
        blocking: true,
        blocked_reason: 'invalid manifest',
        manifest_valid: false,
        manifest_issues: ['name is missing'],
      }),
    )
    expect(wrapper.text()).toContain('Invalid manifest')
    expect(wrapper.text()).toContain('name is missing')
    const install = [...dialogElement().querySelectorAll<HTMLButtonElement>('button')].find(
      (button) => button.textContent?.trim() === 'Install',
    )
    expect(install!.disabled).toBe(true)
  })

  it('rejects an oversized archive before any request (SEC-005)', async () => {
    const api = { installPreflight: vi.fn(), installArchive: vi.fn() }
    const wrapper = mountDialog(api)
    const input = wrapper.find('input[type="file"]')
    const huge = new File([new ArrayBuffer(8)], 'big.zip', { type: 'application/zip' })
    Object.defineProperty(huge, 'size', { value: 65 * 1024 * 1024 })
    Object.defineProperty(input.element, 'files', { value: [huge], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(api.installPreflight).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('64 MiB')
  })
})
