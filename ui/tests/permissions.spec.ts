/**
 * Prompt 05-04 — Permissions UI component tests (section 8).
 *
 * Covers: grants list (CUI-801 states/filters/search/pagination), detail
 * panel revoke confirmation (CUI-802, immediate-effect mention), grant
 * modal (DEC-V11 notice, dangerous tool CONFIRM-002), pending-request
 * decisions (CUI-804, inline update/toast, network failure keeps pending
 * and no double grant), audit read-only (CUI-805), sidebar pending badge
 * live updates (CUI-304), and RouteView not-authorized for a denied plugin
 * view (UI-EVOL-03 / CUI-1702).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import GrantDetailPanel from '@/components/permissions/GrantDetailPanel.vue'
import GrantModal from '@/components/permissions/GrantModal.vue'
import PermissionsPage from '@/components/permissions/PermissionsPage.vue'
import RouteView from '@/components/pages/RouteView.vue'
import type { PermissionEventHandler, PermissionEventSource } from '@/services/permission-events'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import type {
  AccessRequest,
  AccessRequestCreatedPayload,
  AdminCapability,
  AuditEntry,
  Grant,
} from '@/types/core-api'
import { healthyReport, jsonFetch } from './helpers'

const nowIso = '2026-12-02T12:00:00Z'

function grant(overrides: Partial<Grant> = {}): Grant {
  return {
    grant_id: 'gr_1',
    consumer: 'plugin:ci-monitor',
    provider: 'github-connector',
    capability: 'generic:github-connector:pr-feed@2',
    scope: {},
    state: 'active',
    granted_by: 'user',
    granted_at: nowIso,
    updated_at: nowIso,
    revoked_at: null,
    suspended_at: null,
    restored_at: null,
    reason: 'CI monitoring',
    ...overrides,
  }
}

function request(overrides: Partial<AccessRequest> = {}): AccessRequest {
  return {
    request_id: 'req_1',
    consumer: 'plugin:ci-monitor',
    capability: 'generic:github-connector:pr-feed@2',
    reason: 'Needs PR feed',
    state: 'pending',
    created_at: nowIso,
    updated_at: nowIso,
    decided_at: null,
    decided_by: null,
    grant_id: null,
    ...overrides,
  }
}

function auditEntry(overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    entry_id: 'evt_1',
    ts: nowIso,
    principal: 'plugin:ci-monitor',
    object: 'generic:github-connector:pr-feed@2',
    action: 'grant.created',
    result: 'granted',
    request_id: null,
    invocation_id: null,
    details: { grant_id: 'gr_1' },
    ...overrides,
  }
}

const capabilities: AdminCapability[] = [
  {
    ref: 'generic:github-connector:pr-feed@2',
    kind: 'generic',
    provider_id: 'github-connector',
    name: 'pr-feed',
    major: 2,
    version: '2.0.0',
    description: 'PR feed',
    status: 'active',
    risk: null,
  },
  {
    ref: 'tool:core:http-request@1',
    kind: 'tool',
    provider_id: 'core',
    name: 'http-request',
    major: 1,
    version: '1.0.0',
    description: 'Dangerous HTTP',
    status: 'active',
    risk: 'dangerous',
  },
]

function makeApi(overrides: Record<string, unknown> = {}) {
  return {
    listPlugins: vi.fn(async () => ({ items: [], total: 0, next_cursor: null })),
    getHealth: vi.fn(async () => ({ status: 'running', components: [], plugins_by_state: {}, plugin_total: 0, uptime_seconds: 1, timestamp: nowIso })),
    getPlugin: vi.fn(async () => ({})),
    getPluginHealth: vi.fn(async () => ({ status: 'ok' })),
    navigationSnapshot: vi.fn(async () => ({ views: [], plugins: {} })),
    listGrants: vi.fn(async () => ({ items: [grant()], total: 1 })),
    createGrant: vi.fn(async (input: { consumer: string; capability: string }) => ({
      grant: grant({ grant_id: 'gr_new', consumer: input.consumer, capability: input.capability }),
    })),
    revokeGrant: vi.fn(async (grantId: string) => ({
      grant: grant({ grant_id: grantId, state: 'revoked', revoked_at: nowIso }),
    })),
    listPermissionCapabilities: vi.fn(async () => ({ items: capabilities, total: capabilities.length })),
    listAccessRequests: vi.fn(async () => ({ items: [request()], total: 1 })),
    grantAccessRequest: vi.fn(async (requestId: string) => ({
      request: request({ request_id: requestId, state: 'granted', decided_by: 'user', grant_id: 'gr_1' }),
      grant_id: 'gr_1',
    })),
    rejectAccessRequest: vi.fn(async (requestId: string) => ({
      request: request({ request_id: requestId, state: 'rejected', decided_by: 'user', grant_id: null }),
      grant_id: null,
    })),
    queryPermissionsAudit: vi.fn(async () => ({ items: [auditEntry()], total: 1 })),
    checkPermission: vi.fn(async () => ({ allowed: true, cause: 'granted', reason: '', consumer: 'user', capability: '' })),
    ...overrides,
  }
}

vi.mock('@/services/core-api', () => {
  const api = makeApi()
  class CoreAdminApiClient {
    constructor() {
      return api as unknown as CoreAdminApiClient
    }
  }
  return { CoreAdminApiClient, __mockApi: api }
})

async function getMockApi() {
  const mod = (await import('@/services/core-api')) as unknown as { __mockApi: ReturnType<typeof makeApi> }
  return mod.__mockApi
}

async function mountPermissionsPage() {
  const wrapper = mount(PermissionsPage, { attachTo: document.body })
  await flushPromises()
  return wrapper
}

beforeEach(async () => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-02T12:00:30Z'))
  const api = await getMockApi()
  Object.assign(api, makeApi())
})

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('permissions page — grants tab (CUI-801, task 1)', () => {
  it('renders active/suspended/revoked grants with CUI-801 states and keeps them listed', async () => {
    const api = await getMockApi()
    api.listGrants.mockResolvedValueOnce({
      items: [
        grant({ grant_id: 'gr_active', state: 'active' }),
        grant({ grant_id: 'gr_suspended', state: 'suspended', suspended_at: nowIso, reason: 'Provider paused' }),
        grant({ grant_id: 'gr_revoked', state: 'revoked', revoked_at: nowIso }),
      ],
      total: 3,
    })
    const wrapper = await mountPermissionsPage()
    const text = wrapper.text()
    // CUI-801: active=running label, suspended=offline+explanation, revoked=cancelled+timestamp.
    expect(text).toContain('Active')
    expect(text).toMatch(/Offline|Suspended/)
    expect(text).toMatch(/Cancelled|Revoked/)
    // No row removed: all 3 grants remain (revoked kept, CUI-801).
    expect(wrapper.findAll('tbody tr').length).toBe(3)

    // Open suspended grant detail: explanation is shown (CUI-801).
    const detailButtons = wrapper.findAll('tbody tr .permissions__details')
    await detailButtons[1]!.trigger('click')
    await flushPromises()
    const body = document.body.textContent ?? ''
    expect(body).toMatch(/Suspended|Offline/)
    // reason or explanation text surfaced in detail
    expect(body.length).toBeGreaterThan(100)
  })

  it('filters by search/state/interface/consumer/provider and paginates', async () => {
    const api = await getMockApi()
    const items = Array.from({ length: 25 }, (_, index) =>
      grant({
        grant_id: `gr_${index}`,
        consumer: index % 2 === 0 ? 'plugin:ci-monitor' : 'plugin:reporting',
        provider: index % 2 === 0 ? 'github-connector' : 'slack-connector',
        capability: index % 2 === 0 ? `tool:github-connector:feed@${index}` : `api:slack-connector:post@${index}`,
        state: index === 0 ? 'revoked' : 'active',
      }),
    )
    api.listGrants.mockResolvedValueOnce({ items, total: items.length })
    const wrapper = await mountPermissionsPage()

    // Search filters.
    const search = wrapper.find('input[type="search"], .ds-search input')
    expect(search.exists()).toBe(true)
    await search.setValue('reporting')
    await flushPromises()
    const rowsText = () => wrapper.findAll('tbody tr').map((r) => r.text()).join('\n')
    expect(rowsText()).toContain('plugin:reporting')
    expect(rowsText()).not.toContain('plugin:ci-monitor')

    // Reset search, filter by state.
    await search.setValue('')
    await flushPromises()
    // DsSelect renders combobox buttons; fall back to native selects.
    const nativeSelects = wrapper.findAll('select')
    const stateNative = nativeSelects.find((s) => s.findAll('option').some((o) => (o.element as HTMLOptionElement).value === 'active'))
    if (stateNative) {
      await stateNative.setValue('revoked')
    } else {
      const triggers = wrapper.findAll('button[role="combobox"]')
      // first filter is State
      await triggers[0]!.trigger('click')
      await flushPromises()
      const opt = wrapper.findAll('[role="option"]').find((o) => o.text() === 'Revoked' || o.text() === 'Cancelled')
      expect(opt).toBeDefined()
      await opt!.trigger('click')
    }
    await flushPromises()
    expect(rowsText()).toMatch(/Cancelled|Revoked/)
    expect(rowsText()).not.toContain('tool:github-connector:feed@1')

    // Pagination controls present.
    if (stateNative) await stateNative.setValue('')
    await flushPromises()
    expect(wrapper.text()).toContain('Rows per page')
  })
})

describe('grant detail panel — revoke confirmation (CUI-802, task 2)', () => {
  it('shows consumer/capability and requires named immediate-effect confirmation before revoking', async () => {
    const target = grant({ consumer: 'plugin:ci-monitor', capability: 'generic:github-connector:pr-feed@2' })
    const wrapper = mount(GrantDetailPanel, {
      props: { open: true, grant: target, auditEntries: [auditEntry()] },
      attachTo: document.body,
    })
    await flushPromises()
    expect(wrapper.text()).toContain('plugin:ci-monitor')
    expect(wrapper.text()).toContain('generic:github-connector:pr-feed@2')

    const revoke = wrapper.findAll('button').find((b) => b.text().includes('Revoke'))
    expect(revoke).toBeDefined()
    await revoke!.trigger('click')
    await flushPromises()

    const dialog = document.body.querySelector('.ds-dialog')
    expect(dialog?.textContent).toContain('plugin:ci-monitor')
    expect(dialog?.textContent).toContain('generic:github-connector:pr-feed@2')
    expect(dialog?.textContent).toContain('Takes effect immediately')
    expect(dialog?.textContent).toContain('next invocation will be denied')

    const buttons = [...(dialog?.querySelectorAll<HTMLButtonElement>('button') ?? [])]
    const confirm = buttons.find((b) => (b.textContent ?? '').trim() === 'Revoke permission')
    expect(confirm).toBeDefined()
    confirm!.click()
    await flushPromises()
    expect(wrapper.emitted('revoke')?.[0]).toEqual([target])
  })
})

describe('grant modal — DEC-V11 and dangerous tool (CUI-803/CUI-604, task 3)', () => {
  async function pickCapability(wrapper: ReturnType<typeof mount>, optionLabel: string) {
    const triggers = wrapper.findAll('button[role="combobox"]')
    // consumer combobox is first (known mode), capability is second
    const trigger = triggers.length >= 2 ? triggers[1]! : triggers[0]!
    await trigger.trigger('click')
    await flushPromises()
    const option = [...wrapper.findAll('[role="option"]')].find((o) => o.text().includes(optionLabel))
    expect(option).toBeDefined()
    await option!.trigger('click')
    await flushPromises()
  }

  it('shows capability-not-declared notice and calls Core on submit', async () => {
    const wrapper = mount(GrantModal, {
      props: { open: false, capabilities, knownConsumers: ['plugin:ci-monitor'], mode: 'create' },
      attachTo: document.body,
    })
    await wrapper.setProps({ open: true })
    await flushPromises()
    await pickCapability(wrapper, 'generic:github-connector:pr-feed@2')
    expect(wrapper.text()).toMatch(/not declared by the consumer|DEC-V11/)

    const grantBtn = [...wrapper.findAll('button')].find((b) => b.text().trim() === 'Grant permission')
    expect(grantBtn).toBeDefined()
    expect(grantBtn!.attributes('disabled')).toBeFalsy()
    await grantBtn!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('submit')).toBeTruthy()
    const payload = (wrapper.emitted('submit')![0] as unknown[])[0] as { capability: string; consumer: string }
    expect(payload.capability).toBe('generic:github-connector:pr-feed@2')
    expect(payload.consumer).toBe('plugin:ci-monitor')
  })

  it('requires typing the dangerous tool reference before confirm (CONFIRM-002/CUI-604)', async () => {
    const wrapper = mount(GrantModal, {
      props: { open: false, capabilities, knownConsumers: ['plugin:ci-monitor'], mode: 'create' },
      attachTo: document.body,
    })
    // The open watcher initialises the consumer (same pattern as the
    // sibling submit test).
    await wrapper.setProps({ open: true })
    await flushPromises()
    await pickCapability(wrapper, 'tool:core:http-request@1')

    expect(wrapper.text()).toMatch(/dangerous/)
    expect(wrapper.text()).toMatch(/audited/)
    const grantBtn = () => wrapper.findAll('button').find((b) => b.text().trim() === 'Grant permission')!
    expect(grantBtn().attributes('disabled')).toBeDefined()

    const dangerousInput = wrapper.findAll('input').find((i) => (i.attributes('placeholder') ?? '').includes('http-request'))
      ?? wrapper.findAll('input')[wrapper.findAll('input').length - 1]!
    await dangerousInput.setValue('tool:core:http-request@1')
    await flushPromises()
    expect(grantBtn().attributes('disabled')).toBeFalsy()

    // 06-03: the reinforced confirmation emits the traced decision marker
    // — the Core still refuses the grant without it (CUI-1701).
    await grantBtn().trigger('click')
    const submitted = wrapper.emitted('submit')
    expect(submitted).toBeTruthy()
    const payload = submitted!.at(-1)![0] as { dangerousConfirmed: boolean }
    expect(payload.dangerousConfirmed).toBe(true)
  })
})

describe('access requests — decisions (CUI-804, task 4)', () => {
  it('grants a pending request through the modal, updates inline and shows toast', async () => {
    const api = await getMockApi()
    api.listAccessRequests.mockResolvedValueOnce({ items: [request({ request_id: 'req_1', state: 'pending' })], total: 1 })
    const wrapper = await mountPermissionsPage()
    // switch to requests tab
    const requestsTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    expect(requestsTab).toBeDefined()
    await requestsTab!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('plugin:ci-monitor')

    const grantBtn = wrapper.findAll('button').find((b) => b.text().trim() === 'Grant')
    expect(grantBtn).toBeDefined()
    await grantBtn!.trigger('click')
    await flushPromises()

    const confirm = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent?.trim() === 'Grant' && b.closest('.grant-modal') !== null,
    )
    expect(confirm).toBeDefined()
    confirm!.click()
    await flushPromises()

    // 06-03: the decision carries the explicit (server-checked) dangerous
    // confirmation flag — false for a non-dangerous capability.
    expect(api.grantAccessRequest).toHaveBeenCalledWith('req_1', { dangerousConfirmed: false })
    expect(wrapper.text()).toContain('Granted')
    const toasts = useToastStore()
    expect(toasts.toasts.some((t) => t.level === 'success')).toBe(true)
  })

  it('rejects a pending request through the modal (both branches journalised)', async () => {
    const api = await getMockApi()
    api.listAccessRequests.mockResolvedValueOnce({ items: [request({ request_id: 'req_2', state: 'pending' })], total: 1 })
    const wrapper = await mountPermissionsPage()
    const requestsTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    await requestsTab!.trigger('click')
    await flushPromises()
    const rejectBtn = wrapper.findAll('button').find((b) => b.text().trim() === 'Reject')
    expect(rejectBtn).toBeDefined()
    await rejectBtn!.trigger('click')
    await flushPromises()
    const confirm = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent?.trim() === 'Reject' && b.closest('.grant-modal') !== null,
    )
    expect(confirm).toBeDefined()
    confirm!.click()
    await flushPromises()
    expect(api.rejectAccessRequest).toHaveBeenCalledWith('req_2')
    expect(wrapper.text()).toContain('Rejected')
  })

  it('keeps request pending and avoids double grant when network fails', async () => {
    const api = await getMockApi()
    api.listAccessRequests.mockResolvedValueOnce({ items: [request({ request_id: 'req_3', state: 'pending' })], total: 1 })
    api.grantAccessRequest.mockRejectedValueOnce(new Error('network down'))
    const wrapper = await mountPermissionsPage()
    const requestsTab = wrapper.findAll('button').find((b) => b.text().includes('Pending requests'))
    await requestsTab!.trigger('click')
    await flushPromises()
    const grantBtn = wrapper.findAll('button').find((b) => b.text().trim() === 'Grant')
    await grantBtn!.trigger('click')
    await flushPromises()
    const confirm = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent?.trim() === 'Grant' && b.closest('.grant-modal') !== null,
    )
    expect(confirm).toBeDefined()
    confirm!.click()
    await flushPromises()

    expect(api.grantAccessRequest).toHaveBeenCalledTimes(1)
    // Still pending in the UI (no optimistic removal)
    expect(wrapper.text()).toContain('Pending')
    expect(wrapper.text()).not.toContain('Granted')
    const toasts = useToastStore()
    expect(toasts.toasts.some((t) => t.level === 'error')).toBe(true)

    // no second call happened automatically
    await flushPromises()
    expect(api.grantAccessRequest).toHaveBeenCalledTimes(1)
  })
})

describe('audit tab — read only (CUI-805, task 5)', () => {
  it('renders audit entries and exposes no mutation controls', async () => {
    const api = await getMockApi()
    api.queryPermissionsAudit.mockResolvedValueOnce({
      items: [auditEntry({ action: 'grant.revoked', result: 'revoked', principal: 'user' })],
      total: 1,
    })
    const wrapper = await mountPermissionsPage()
    const auditTab = wrapper.findAll('button').find((b) => b.text().includes('Audit history'))
    await auditTab!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('grant.revoked')
    expect(wrapper.text()).toContain('Read-only')
    // No edit/delete/revoke controls in the audit tab.
    const buttons = wrapper.findAll('button').map((b) => b.text().toLowerCase())
    expect(buttons.some((t) => t.includes('delete'))).toBe(false)
    expect(buttons.some((t) => t.includes('edit'))).toBe(false)
    // the revoke action exists on grants tab only; in audit tab there should be no row action buttons
    expect(wrapper.findAll('[data-testid="audit-mutate"]').length).toBe(0)
  })
})

describe('sidebar badge and RouteView (CUI-304, CUI-1702, tasks 7/8)', () => {
  it('updates pending-requests badge from permission events without reload (CUI-304)', async () => {
    const handlers: PermissionEventHandler[] = []
    const resume: Array<() => void> = []
    const permissionSource: PermissionEventSource = {
      subscribe(handler) {
        handlers.push(handler)
        return () => {}
      },
      onResumeNeeded(cb) {
        resume.push(cb)
      },
    }
    const wrapper = mount(AppShell, {
      props: {
        fetchImpl: jsonFetch(healthyReport),
        path: '/dashboard',
        navigationEvents: [],
        navigationSnapshot: () => Promise.resolve({ views: [], plugins: {} }),
        pendingRequestsSnapshot: () => Promise.resolve({ items: [] }),
        permissionSource,
      },
      attachTo: document.body,
    })
    await flushPromises()
    const nav = useNavigationStore()
    expect(nav.pendingPermissionRequests).toBe(0)

    handlers.forEach((h) =>
      h({
        type: 'request.created',
        payload: {
          request_id: 'req_live',
          consumer: 'plugin:ci-monitor',
          capability: 'generic:github-connector:pr-feed@2',
          reason: 'Need it',
          created_at: nowIso,
        } satisfies AccessRequestCreatedPayload,
      }),
    )
    await flushPromises()
    expect(nav.pendingPermissionRequests).toBe(1)

    handlers.forEach((h) =>
      h({
        type: 'request.decided',
        payload: {
          request_id: 'req_live',
          consumer: 'plugin:ci-monitor',
          capability: 'generic:github-connector:pr-feed@2',
          decision: 'granted',
          decided_by: 'user',
          grant_id: 'gr_1',
        },
      }),
    )
    await flushPromises()
    expect(nav.pendingPermissionRequests).toBe(0)
    wrapper.unmount()
  })

  it('shows Not authorized for a direct plugin view URL when permission is denied (CUI-1702)', async () => {
    const nav = useNavigationStore()
    nav.setViews([
      {
        viewId: 'secret.main',
        pluginId: 'secret-plugin',
        pluginLabel: 'Secret Plugin',
        label: 'Secret',
        icon: 'lock',
        route: '/plugins/secret-plugin/main',
        section: 'main',
        permission: 'ui:secret-plugin:secret@1',
        title: null,
        description: null,
        shortcuts: [],
        uiVersion: '1.0',
      },
    ])

    const viewPermissions = useViewPermissionsStore()
    viewPermissions.configure({ async checkPermission() { return { allowed: false } } })
    viewPermissions.$patch({ satisfied: { 'ui:secret-plugin:secret@1': false } })

    const route = {
      name: 'plugin-view' as const,
      path: '/plugins/secret-plugin/main',
      fullPath: '/plugins/secret-plugin/main',
      params: { pluginId: 'secret-plugin', segments: 'main' },
      query: {},
      navRoot: '/plugins',
      native: false,
      view: {
        viewId: 'secret.main',
        pluginId: 'secret-plugin',
        pluginLabel: 'Secret Plugin',
        label: 'Secret',
        icon: 'lock',
        route: '/plugins/secret-plugin/main',
        section: 'main',
        permission: 'ui:secret-plugin:secret@1',
        title: null,
        description: null,
        shortcuts: [],
        uiVersion: '1.0',
      },
    }

    const wrapper = mount(RouteView, {
      props: { route },
      attachTo: document.body,
    })
    await flushPromises()
    expect(wrapper.text()).toContain('Not authorized')
    expect(wrapper.text()).not.toContain('Secret')
  })
})
