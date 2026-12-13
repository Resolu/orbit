import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CapabilitiesPage from '@/components/capabilities/CapabilitiesPage.vue'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'

const api = {
  listCapabilities: vi.fn(),
  getCapability: vi.fn(),
  listAccessRequests: vi.fn(),
  grantAccessRequest: vi.fn(),
  rejectAccessRequest: vi.fn(),
  listPermissionCapabilities: vi.fn(),
  createGrant: vi.fn(),
}

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    listCapabilities = api.listCapabilities
    getCapability = api.getCapability
    listAccessRequests = api.listAccessRequests
    grantAccessRequest = api.grantAccessRequest
    rejectAccessRequest = api.rejectAccessRequest
    listPermissionCapabilities = api.listPermissionCapabilities
    createGrant = api.createGrant
  },
}))

function catalog() {
  return {
    items: [
      {
        ref: 'api:demo-provider:echo@1',
        kind: 'api',
        provider: { plugin_id: 'demo-provider', plugin_name: 'Demo Provider', plugin_state: 'active' },
        name: 'echo',
        major: 1,
        version: '1.0.0',
        description: 'Echo API',
        availability: { status: 'available', label: 'Available', reason: null, updated_at: null, provider_state: 'active' },
        access: { grants_active: 1, requests_pending: 1 },
      },
      {
        ref: 'tool:demo-provider:search@1',
        kind: 'tool',
        provider: { plugin_id: 'demo-provider', plugin_name: 'Demo Provider', plugin_state: 'active' },
        name: 'search',
        major: 1,
        version: '1.0.0',
        description: 'Search tool',
        availability: { status: 'available', label: 'Available', reason: null, updated_at: null, provider_state: 'active' },
        access: { grants_active: 0, requests_pending: 0 },
      },
    ],
    total: 2,
  }
}

function detail() {
  return {
    ...catalog().items[0],
    consumers: [
      { consumer: 'plugin:consumer-a', state: 'granted', grant_id: 'gr_1', granted_at: null, granted_by: 'user', request_id: null, reason: null, requested_at: null },
      { consumer: 'plugin:consumer-b', state: 'request_pending', grant_id: null, granted_at: null, granted_by: null, request_id: 'ar_1', reason: 'Need echo', requested_at: null },
    ],
    input_schema: { type: 'object' },
    output_schema: { type: 'object' },
    idempotent: false,
    registered_at: null,
    updated_at: null,
  }
}

async function pickCombobox(
  wrapper: ReturnType<typeof mount>,
  index: number,
  optionLabel: string,
): Promise<void> {
  const triggers = wrapper.findAll('button[role="combobox"]')
  expect(triggers[index]).toBeTruthy()
  await triggers[index]!.trigger('click')
  await flushPromises()
  const option = [...wrapper.findAll('[role="option"]')].find((o) => o.text() === optionLabel)
  expect(option).toBeDefined()
  await option!.trigger('click')
  await flushPromises()
}

describe('CapabilitiesPage (04-09)', () => {
  beforeEach(() => {
    useToastStore().clear()
    try { useViewPermissionsStore().$reset() } catch { /* setup store */ }
    useNavigationStore().$patch({ pendingPermissionRequests: 0 })
    api.listCapabilities.mockReset().mockResolvedValue(catalog())
    api.listAccessRequests.mockReset().mockResolvedValue({
      items: [{ request_id: 'ar_1', consumer: 'plugin:consumer-b', capability: 'api:demo-provider:echo@1', reason: 'Need echo', state: 'pending', created_at: '2026-01-01T00:00:00Z', updated_at: null, decided_at: null, decided_by: null, grant_id: null }],
      total: 1,
    })
    api.getCapability.mockReset().mockResolvedValue(detail())
    api.listPermissionCapabilities.mockReset().mockResolvedValue({ items: [], total: 0 })
    api.grantAccessRequest.mockReset().mockResolvedValue({ request: { request_id: 'ar_1', state: 'granted' }, grant_id: 'gr_2' })
    api.rejectAccessRequest.mockReset().mockResolvedValue({ request: { request_id: 'ar_1', state: 'rejected' }, grant_id: null })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('renders catalogue with filters/tabs, search and opens detail panel', async () => {
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()

    expect(wrapper.text()).toContain('Capabilities')
    expect(wrapper.text()).toContain('api:demo-provider:echo@1')
    expect(wrapper.text()).toContain('Demo Provider')
    expect(wrapper.text()).toContain('1 / 1')
    expect(wrapper.text()).toContain('Available')
    // CUI-304 sidebar badge coherence updated by controller
    const nav = useNavigationStore()
    expect(nav.pendingPermissionRequests).toBe(1)

    // tabs counts
    expect(wrapper.text()).toContain('All (2)')
    expect(wrapper.text()).toContain('Authorized (1)')
    expect(wrapper.text()).toContain('Pending requests (1)')

    // search
    const search = wrapper.find('input[type="search"]')
    await search.setValue('echo')
    await flushPromises()
    expect(wrapper.text()).toContain('api:demo-provider:echo@1')
    expect(wrapper.text()).not.toContain('tool:demo-provider:search@1')
    await search.setValue('')
    await flushPromises()

    // authorization filter (comboboxes: type=0, provider=1, authorization=2)
    await pickCombobox(wrapper, 2, 'Not authorized')
    expect(wrapper.text()).toContain('tool:demo-provider:search@1')
    expect(wrapper.text()).not.toContain('api:demo-provider:echo@1')
    await pickCombobox(wrapper, 2, 'Pending requests')
    expect(wrapper.text()).toContain('api:demo-provider:echo@1')
    expect(wrapper.text()).not.toContain('tool:demo-provider:search@1')
    await pickCombobox(wrapper, 2, 'Authorized')
    expect(wrapper.text()).toContain('api:demo-provider:echo@1')
    await pickCombobox(wrapper, 2, 'All')

    // open detail (first row = echo)
    const detailsBtns = wrapper.findAll('button').filter((b) => b.text() === 'Details')
    await detailsBtns[0]!.trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('Capability — api:demo-provider:echo@1')
    expect(api.getCapability).toHaveBeenCalled()

    // filter by kind (combobox 0 = type) — close the detail panel first
    const closePanel = wrapper.findAll('button').find((b) => b.attributes('aria-label') === 'Close panel')
    expect(closePanel).toBeTruthy()
    await closePanel!.trigger('click')
    await flushPromises()
    await pickCombobox(wrapper, 0, 'tool')
    expect(wrapper.text()).toContain('tool:demo-provider:search@1')
    expect(wrapper.text()).not.toContain('api:demo-provider:echo@1')
    wrapper.unmount()
  })

  it('shows pending requests tab and grants via existing flow', async () => {
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()
    const pendingTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    await pendingTab!.trigger('click')
    await flushPromises()
    const grant = wrapper.findAll('button').find((b) => b.text() === 'Grant')
    await grant!.trigger('click')
    await flushPromises()
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).toBeTruthy()
    const grantBtn = Array.from(dialog!.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Grant')
    grantBtn!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    await flushPromises()
    // 06-03: the decision carries the explicit (server-checked)
    // dangerous confirmation flag — false for a non-dangerous capability.
    expect(api.grantAccessRequest).toHaveBeenCalledWith('ar_1', { dangerousConfirmed: false })
    wrapper.unmount()
  })

  it('shows pending requests tab and decides grant/reject via existing flow', async () => {
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()

    const pendingTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    expect(pendingTab).toBeTruthy()
    await pendingTab!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('plugin:consumer-b')
    expect(wrapper.text()).toContain('Need echo')

    const reject = wrapper.findAll('button').find((b) => b.text() === 'Reject')
    expect(reject).toBeTruthy()
    await reject!.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('Decide access request')
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).toBeTruthy()
    const rejectBtn = Array.from(dialog!.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Reject')
    expect(rejectBtn).toBeTruthy()
    rejectBtn!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    await flushPromises()
    expect(api.rejectAccessRequest).toHaveBeenCalledWith('ar_1')
    expect(api.grantAccessRequest).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('shows empty states and reset filters', async () => {
    api.listCapabilities.mockResolvedValueOnce({ items: [], total: 0 })
    api.listAccessRequests.mockResolvedValueOnce({ items: [], total: 0 })
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.text()).toContain('No capabilities exposed')
    wrapper.unmount()

    api.listCapabilities.mockResolvedValueOnce(catalog())
    api.listAccessRequests.mockResolvedValueOnce({ items: [], total: 0 })
    const wrapper2 = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    const search = wrapper2.find('input[type="search"]')
    await search.setValue('zzzz-no-match')
    await flushPromises()
    expect(wrapper2.text()).toContain('No capabilities match the current filters')
    const reset = wrapper2.findAll('button').find((b) => b.text().includes('Reset filters'))
    expect(reset).toBeTruthy()
    await reset!.trigger('click')
    await flushPromises()
    expect(wrapper2.text()).toContain('api:demo-provider:echo@1')
    wrapper2.unmount()
  })

  it('deep link opens detail panel', async () => {
    const wrapper = mount(CapabilitiesPage, { props: { initialRef: 'api:demo-provider:echo@1' }, attachTo: document.body })
    await flushPromises()
    await flushPromises()
    expect(api.getCapability).toHaveBeenCalledWith('api:demo-provider:echo@1')
    expect(document.body.textContent).toContain('Capability — api:demo-provider:echo@1')
    wrapper.unmount()
  })

  it('shows loading and error with retry', async () => {
    let resolveList!: (v: unknown) => void
    api.listCapabilities.mockReturnValueOnce(new Promise((r) => { resolveList = r }))
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    expect(wrapper.findAll('.ds-skeleton').length).toBeGreaterThan(0)
    resolveList(catalog())
    await flushPromises()
    await flushPromises()
    expect(wrapper.text()).toContain('api:demo-provider:echo@1')
    wrapper.unmount()

    api.listCapabilities.mockRejectedValueOnce({ code: 'NETWORK' })
    const wrapper2 = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()
    expect(wrapper2.text()).toContain('The capabilities could not be loaded.')
    api.listCapabilities.mockResolvedValueOnce(catalog())
    const retry = wrapper2.findAll('button').find((b) => b.text().includes('Retry'))
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper2.text()).toContain('api:demo-provider:echo@1')
    wrapper2.unmount()
  })

  it('keeps request pending on network failure (no double grant)', async () => {
    api.grantAccessRequest.mockRejectedValueOnce({ code: 'NETWORK' })
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()
    const pendingTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    await pendingTab!.trigger('click')
    await flushPromises()
    const grant = wrapper.findAll('button').find((b) => b.text() === 'Grant')
    await grant!.trigger('click')
    await flushPromises()
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).toBeTruthy()
    const grantBtn = Array.from(dialog!.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Grant')
    expect(grantBtn).toBeTruthy()
    grantBtn!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    await flushPromises()
    expect(api.grantAccessRequest).toHaveBeenCalledTimes(1)
    // request still visible (not removed) because load failed to apply decision only via API; list unchanged
    expect(wrapper.text()).toContain('plugin:consumer-b')
    wrapper.unmount()
  })

  it('opens detail, shows consumers/contract and allows reject from panel', async () => {
    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()

    const detailsBtns = wrapper.findAll('button').filter((b) => b.text() === 'Details')
    await detailsBtns[0]!.trigger('click')
    await flushPromises()

    const body = document.body.textContent ?? ''
    expect(body).toContain('Capability — api:demo-provider:echo@1')
    expect(body).toContain('plugin:consumer-a')
    expect(body).toContain('plugin:consumer-b')
    expect(body).toContain('Need echo')
    expect(body).toContain('Input schema')
    expect(body).toContain('View audit')
    expect(body).toContain('View provider')

    const panelReject = Array.from(document.body.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Reject')
    expect(panelReject).toBeTruthy()
    panelReject!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).toBeTruthy()
    const modalReject = Array.from(dialog!.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Reject')
    expect(modalReject).toBeTruthy()
    modalReject!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    await flushPromises()
    expect(api.rejectAccessRequest).toHaveBeenCalledWith('ar_1')
    wrapper.unmount()
  })

  it('filters by provider and surfaces availability, consumer states and partial contract (CUI-704)', async () => {
    const other = {
      ref: 'mcp:other-provider:feed@2',
      kind: 'mcp',
      provider: { plugin_id: 'other-provider', plugin_name: 'Other Provider', plugin_state: 'stopped' },
      name: 'feed',
      major: 2,
      version: '2.0.0',
      description: 'Feed MCP',
      availability: {
        status: 'unavailable',
        label: 'Unavailable',
        reason: 'Provider is stopped',
        updated_at: '2026-01-02T00:00:00Z',
        provider_state: 'stopped',
      },
      access: { grants_active: 0, requests_pending: 1 },
    }
    api.listCapabilities.mockReset().mockResolvedValue({ items: [...catalog().items, other], total: 3 })
    api.listAccessRequests.mockReset().mockResolvedValue({ items: [], total: 0 })
    api.getCapability.mockReset().mockResolvedValue({
      ...other,
      consumers: [
        { consumer: 'plugin:consumer-a', state: 'granted', grant_id: 'gr_1', granted_at: null, granted_by: 'user', request_id: null, reason: null, requested_at: null },
        { consumer: 'plugin:consumer-b', state: 'request_pending', grant_id: null, granted_at: null, granted_by: null, request_id: 'ar_9', reason: 'Need feed', requested_at: null },
        { consumer: 'plugin:consumer-c', state: 'not_authorized', grant_id: null, granted_at: null, granted_by: null, request_id: null, reason: null, requested_at: null },
      ],
      input_schema: { type: 'object' },
      output_schema: {},
      idempotent: true,
      registered_at: null,
      updated_at: null,
    })

    const wrapper = mount(CapabilitiesPage, { attachTo: document.body })
    await flushPromises()
    await flushPromises()

    await pickCombobox(wrapper, 1, 'Other Provider (other-provider)')
    expect(wrapper.text()).toContain('mcp:other-provider:feed@2')
    expect(wrapper.text()).not.toContain('api:demo-provider:echo@1')

    const detailsBtns = wrapper.findAll('button').filter((b) => b.text() === 'Details')
    await detailsBtns[0]!.trigger('click')
    await flushPromises()

    const body = document.body.textContent ?? ''
    expect(body).toContain('Unavailable')
    expect(body).toContain('Provider is stopped')
    expect(body).toContain('plugin:consumer-a')
    expect(body).toContain('plugin:consumer-b')
    expect(body).toContain('plugin:consumer-c')
    expect(body).toContain('Granted')
    expect(body).toContain('Request pending')
    expect(body).toContain('Not authorized')
    expect(body).toContain('Input schema')
    expect(body).toContain('Contract could not be fully resolved.')
    wrapper.unmount()
  })
})
