/**
 * Prompt 06-03 — Tools UI component tests (section 8).
 *
 * Covers: the catalogue rendering (CUI-601 risk badges on the three
 * levels, distinct `core` badge, CUI-602 withdrawn state and its
 * event-driven marking + reconciliation drop), the detail panel with the
 * consumer access union (CUI-603/104), the grant flow (CUI-803
 * consequences; CUI-604 reinforced confirmation — the simple confirmation
 * never exists for a dangerous tool), the revocation flow (CUI-802
 * immediate-effect confirmation), the « Accès par plugin » reverse view
 * (CUI-506 suggestions, activation/removal) and the failure paths
 * (CUI-1703 typed errors, no double grant).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ToolsPage from '@/components/tools/ToolsPage.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import ToolRiskBadge from '@/components/tools/ToolRiskBadge.vue'
import type { ToolEvent, ToolEventHandler, ToolEventSource } from '@/services/tools-events'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import type { Grant, ToolCatalogItem, ToolConsumer, ToolDetail } from '@/types/core-api'

const nowIso = '2026-12-11T12:00:00Z'

function toolItem(overrides: Partial<ToolCatalogItem> = {}): ToolCatalogItem {
  return {
    ref: 'tool:core:clock-now@1',
    name: 'clock-now',
    provider: { plugin_id: 'core', plugin_name: null, plugin_state: 'active', is_core: true },
    major: 1,
    version: '1.0.0',
    description: 'Current time',
    risk: 'safe',
    audited: false,
    idempotent: true,
    timeout_default: 10,
    availability: {
      status: 'available',
      label: 'Available',
      reason: null,
      updated_at: null,
      provider_state: 'active',
    },
    access: { grants_active: 0, requests_pending: 0 },
    ...overrides,
  }
}

const SAFE_TOOL = toolItem()
const EFFECTFUL_TOOL = toolItem({
  ref: 'tool:core:file-read@1',
  name: 'file-read',
  risk: 'effectful',
  description: 'Reads a file',
  audited: true,
})
const DANGEROUS_TOOL = toolItem({
  ref: 'tool:demo-provider:shell-exec@1',
  name: 'shell-exec',
  provider: { plugin_id: 'demo-provider', plugin_name: 'Demo Provider', plugin_state: 'active', is_core: false },
  risk: 'dangerous',
  audited: true,
  description: 'Runs a command',
})
const WITHDRAWN_TOOL = toolItem({
  ref: 'tool:demo-provider:ml.classify@1',
  name: 'ml.classify',
  provider: { plugin_id: 'demo-provider', plugin_name: 'Demo Provider', plugin_state: 'active', is_core: false },
  risk: 'safe',
  availability: {
    status: 'withdrawn',
    label: 'Withdrawn — provider stopping',
    reason: 'Provider stopped',
    updated_at: nowIso,
    provider_state: 'stopping',
  },
})

function consumer(overrides: Partial<ToolConsumer> = {}): ToolConsumer {
  return {
    consumer: 'plugin:ci-monitor',
    state: 'granted',
    grant_id: 'gr_1',
    granted_at: nowIso,
    granted_by: 'user',
    request_id: null,
    reason: null,
    requested_at: null,
    last_invocation: null,
    ...overrides,
  }
}

function toolDetail(overrides: Partial<ToolDetail> = {}): ToolDetail {
  return {
    ...DANGEROUS_TOOL,
    consumers: [
      consumer(),
      consumer({
        consumer: 'plugin:reporting',
        state: 'not_authorized',
        grant_id: null,
        granted_at: null,
        granted_by: null,
      }),
      consumer({
        consumer: 'plugin:summarizer',
        state: 'request_pending',
        grant_id: null,
        request_id: 'req_9',
        reason: 'Needs shell access',
        requested_at: nowIso,
      }),
    ],
    input_schema: { type: 'object', properties: { command: { type: 'string' } } },
    output_schema: {},
    registered_at: nowIso,
    updated_at: nowIso,
    ...overrides,
  }
}

function grantOf(overrides: Partial<Grant> = {}): Grant {
  return {
    grant_id: 'gr_1',
    consumer: 'plugin:ci-monitor',
    provider: 'core',
    capability: 'tool:core:clock-now@1',
    scope: {},
    state: 'active',
    granted_by: 'user',
    granted_at: nowIso,
    updated_at: nowIso,
    revoked_at: null,
    suspended_at: null,
    restored_at: null,
    reason: '',
    ...overrides,
  }
}

const api = {
  listTools: vi.fn(),
  getTool: vi.fn(),
  listToolRecommendations: vi.fn(),
  listGrants: vi.fn(),
  createGrant: vi.fn(),
  revokeGrant: vi.fn(),
  grantAccessRequest: vi.fn(),
  rejectAccessRequest: vi.fn(),
}

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    listTools = api.listTools
    getTool = api.getTool
    listToolRecommendations = api.listToolRecommendations
    listGrants = api.listGrants
    createGrant = api.createGrant
    revokeGrant = api.revokeGrant
    grantAccessRequest = api.grantAccessRequest
    rejectAccessRequest = api.rejectAccessRequest
  },
}))

/** Injectable fake of the live event source (no WebSocket in tests). */
function fakeEventSource(): { source: ToolEventSource; emit: (event: ToolEvent) => void } {
  const handlers = new Set<ToolEventHandler>()
  return {
    source: {
      subscribe(handler: ToolEventHandler): () => void {
        handlers.add(handler)
        return () => {
          handlers.delete(handler)
        }
      },
      onResumeNeeded(): void {
        /* unused in these scenarios */
      },
    },
    emit(event: ToolEvent): void {
      for (const handler of handlers) handler(event)
    },
  }
}

function recommendations() {
  return {
    items: [
      {
        plugin_id: 'ci-monitor',
        plugin_name: 'CI Monitor',
        state: 'active',
        tools: [
          {
            ref: 'tool:core:clock-now@1',
            provider: 'core',
            name: 'clock-now',
            registered: true,
            description: 'Current time',
            risk: 'safe',
            authorization_state: 'not_authorized',
          },
          {
            ref: 'tool:demo-provider:shell-exec@1',
            provider: 'demo-provider',
            name: 'shell-exec',
            registered: true,
            description: 'Runs a command',
            risk: 'dangerous',
            authorization_state: 'not_authorized',
          },
          {
            ref: 'tool:demo-provider:gone@1',
            provider: 'demo-provider',
            name: 'gone',
            registered: false,
            description: '',
            risk: null,
            authorization_state: 'not_authorized',
          },
        ],
      },
    ],
    total: 1,
  }
}

function catalog() {
  return { items: [SAFE_TOOL, EFFECTFUL_TOOL, DANGEROUS_TOOL, WITHDRAWN_TOOL], total: 4 }
}

async function mounted(props: Record<string, unknown> = {}) {
  const wrapper = mount(ToolsPage, {
    props: { eventSource: null, ...props },
    attachTo: document.body,
  })
  await flushPromises()
  await flushPromises()
  return wrapper
}

function riskBadge(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('[data-testid="tool-risk-badge"]').find((badge) => badge.text().includes(label))
}

function tableRow(wrapper: ReturnType<typeof mount>, ref: string) {
  return wrapper.findAll('tbody tr').find((row) => row.text().includes(ref))
}

function openDetail(wrapper: ReturnType<typeof mount>, ref: string) {
  const row = tableRow(wrapper, ref)
  expect(row, `row of ${ref}`).toBeDefined()
  const details = [...row!.findAll('button')].find((button) => button.text() === 'Details')
  expect(details, `Details button of ${ref}`).toBeDefined()
  return details!.trigger('click')
}

/** Structural scope accepted by {@link findButton} (page or dialog wrapper). */
type ButtonScope = { findAll(selector: string): Array<{ text(): string; classes(): string[]; attributes(name: string): string | undefined; trigger(event: string): Promise<void> }> }

function findButton(scope: ButtonScope, label: string) {
  const button = [...scope.findAll('button')].find((candidate) => candidate.text().trim() === label)
  expect(button, `button ${label}`).toBeDefined()
  return button!
}

describe('ToolsPage (06-03)', () => {
  beforeEach(() => {
    useToastStore().clear()
    try {
      useViewPermissionsStore().$reset()
    } catch {
      /* setup store */
    }
    useNavigationStore().$patch({ pendingPermissionRequests: 0 })
    api.listTools.mockReset().mockResolvedValue(catalog())
    api.getTool.mockReset().mockResolvedValue(toolDetail())
    api.listToolRecommendations.mockReset().mockResolvedValue(recommendations())
    api.listGrants.mockReset().mockResolvedValue({ items: [grantOf()], total: 1 })
    api.createGrant.mockReset().mockImplementation(async (input: { consumer: string; capability: string }) =>
      grantOf({ grant_id: 'gr_new', consumer: input.consumer, capability: input.capability }),
    )
    api.revokeGrant.mockReset().mockImplementation(async (grantId: string) =>
      grantOf({ grant_id: grantId, state: 'revoked', revoked_at: nowIso }),
    )
    api.grantAccessRequest.mockReset().mockResolvedValue({
      request: { request_id: 'req_9', state: 'granted' },
      grant_id: 'gr_2',
    })
    api.rejectAccessRequest.mockReset().mockResolvedValue({
      request: { request_id: 'req_9', state: 'rejected' },
      grant_id: null,
    })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('renders the catalogue with the three risk badges, the distinct core badge and the withdrawn state', async () => {
    const wrapper = await mounted()

    const text = wrapper.text()
    expect(text).toContain('tool:core:clock-now@1')
    expect(text).toContain('tool:core:file-read@1')
    expect(text).toContain('tool:demo-provider:shell-exec@1')

    // CUI-601: one badge per risk level with its descriptive tooltip —
    // never the colour alone; the triangle-alert glyph exists only on the
    // dangerous badge.
    const badgeComponents = wrapper.findAllComponents(ToolRiskBadge)
    const tooltipOf = (risk: string): string => {
      const component = badgeComponents.find((badge) => badge.props('risk') === risk)
      expect(component, `badge of risk ${risk}`).toBeDefined()
      return String(component!.findComponent(DsTooltip).props('label'))
    }
    expect(tooltipOf('safe')).toContain('Read-only tool')
    expect(tooltipOf('effectful')).toContain('Effectful tool')
    expect(tooltipOf('dangerous')).toContain('Dangerous tool')
    const dangerousBadge = riskBadge(wrapper, 'dangerous')!
    const safeBadge = riskBadge(wrapper, 'safe')!
    expect(dangerousBadge.find('.tool-risk__glyph').exists()).toBe(true)
    expect(safeBadge.find('.tool-risk__glyph').exists()).toBe(false)

    // The native provider renders the distinct `core` badge (DEC-P12) and
    // never a plugin link; a plugin provider renders its detail link.
    const coreBadge = wrapper.findAll('.ds-badge--accent').find((node) => node.text().trim() === 'core')
    expect(coreBadge).toBeDefined()
    expect(tableRow(wrapper, 'tool:core:clock-now@1')!.text()).not.toContain('View provider')

    // CUI-602: the withdrawn row renders withdrawn, never available.
    const withdrawnRow = tableRow(wrapper, 'tool:demo-provider:ml.classify@1')!
    expect(withdrawnRow.text()).toContain('Withdrawn')
    expect(withdrawnRow.find('[data-state="offline"]').exists()).toBe(true)
  })

  it('narrows the catalogue with the risk filter and the search', async () => {
    const wrapper = await mounted()

    // Risk filter: dangerous only (CUI-601 axis).
    const selects = wrapper.findAll('button[role="combobox"]')
    expect(selects.length).toBeGreaterThanOrEqual(3)
    await selects[1]!.trigger('click')
    await flushPromises()
    const dangerousOption = [...wrapper.findAll('[role="option"]')].find(
      (option) => option.text() === 'dangerous',
    )
    expect(dangerousOption).toBeDefined()
    await dangerousOption!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('tool:demo-provider:shell-exec@1')
    expect(wrapper.text()).not.toContain('tool:core:clock-now@1')

    // Search on the reference (COMP-SEARCH-001) narrows further.
    const search = wrapper.find('input[type="search"]')
    expect(search.exists()).toBe(true)
    await search.setValue('shell')
    await flushPromises()
    expect(wrapper.text()).toContain('tool:demo-provider:shell-exec@1')

    // An impossible search shows the filtered empty state.
    await search.setValue('needle-in-haystack')
    await flushPromises()
    expect(wrapper.text()).toContain('No tools match the current filters')
  })

  it('marks a tool withdrawn from the live event then drops it after reconciliation (CUI-602)', async () => {
    vi.useFakeTimers()
    try {
      const { source, emit } = fakeEventSource()
      api.listTools.mockResolvedValue({ items: [SAFE_TOOL, DANGEROUS_TOOL], total: 2 })
      const wrapper = await mounted({ eventSource: source })

      expect(wrapper.text()).toContain('tool:core:clock-now@1')
      expect(tableRow(wrapper, 'tool:core:clock-now@1')!.find('[data-state="running"]').exists()).toBe(true)

      // The Core signals the withdrawal (LC-006 event): the row is marked
      // withdrawn locally — never left as an active ghost.
      emit({
        type: 'capability.withdrawn',
        pluginId: 'core',
        capabilityRef: 'tool:core:clock-now@1',
      })
      await flushPromises()
      const markedRow = tableRow(wrapper, 'tool:core:clock-now@1')!
      expect(markedRow.text()).toContain('Withdrawn')
      expect(markedRow.find('[data-state="offline"]').exists()).toBe(true)
      expect(markedRow.find('[data-state="running"]').exists()).toBe(false)

      // The GET reconciliation (DEC-T13) drops the row the Core removed;
      // the surviving row was never rendered as a ghost.
      api.listTools.mockResolvedValue({ items: [DANGEROUS_TOOL], total: 1 })
      vi.advanceTimersByTime(1300)
      await flushPromises()
      await flushPromises()
      expect(wrapper.text()).not.toContain('tool:core:clock-now@1')
      expect(wrapper.text()).toContain('tool:demo-provider:shell-exec@1')
    } finally {
      vi.useRealTimers()
    }
  })

  it('opens the detail panel with the consumer access union (CUI-603/104)', async () => {
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:demo-provider:shell-exec@1')
    await flushPromises()

    const panel = wrapper.find('.ds-side-panel')
    expect(panel.exists()).toBe(true)
    const panelText = panel.text()
    expect(panelText).toContain('tool:demo-provider:shell-exec@1')
    expect(panelText).toContain('Demo Provider')
    expect(panelText).toContain('Access by consumer')
    expect(panelText).toContain('plugin:ci-monitor')
    expect(panelText).toContain('Granted')
    expect(panelText).toContain('plugin:reporting')
    expect(panelText).toContain('Not authorized')
    expect(panelText).toContain('plugin:summarizer')
    expect(panelText).toContain('Request pending')
    // The declared contract is rendered collapsed (CAP-002/CUI-904).
    expect(panelText).toContain('Input schema')
    // The audit cross-link (CUI-805, read-only).
    expect(panelText).toContain('View audit history')
  })

  it('grants a safe tool through the consequences confirmation (CUI-803)', async () => {
    api.getTool.mockResolvedValue(
      toolDetail({
        ...SAFE_TOOL,
        consumers: [consumer({ consumer: 'plugin:reporting', state: 'not_authorized', grant_id: null })],
      }),
    )
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:core:clock-now@1')
    await flushPromises()

    const panel = wrapper.find('.ds-side-panel')
    await findButton(panel, 'Grant').trigger('click')
    await flushPromises()

    const dialog = wrapper.find('.tool-grant')
    expect(dialog.exists()).toBe(true)
    // CUI-803: consequences in domain language — checked, journalised,
    // revocable. No typed confirmation for a safe tool.
    expect(dialog.text()).toContain('Consequences')
    expect(dialog.text()).toContain('Every invocation is checked and journalised')
    expect(dialog.text()).not.toContain('Type the tool reference to confirm')

    await findButton(dialog, 'Grant access').trigger('click')
    await flushPromises()

    expect(api.createGrant).toHaveBeenCalledWith(
      expect.objectContaining({
        consumer: 'plugin:reporting',
        capability: 'tool:core:clock-now@1',
      }),
    )
    expect(api.createGrant).not.toHaveBeenCalledWith(
      expect.objectContaining({ dangerous_confirmed: true }),
    )
    expect(useToastStore().toasts.some((toast) => toast.level === 'success')).toBe(true)
  })

  it('requires the reinforced confirmation for a dangerous tool (CUI-604/CONFIRM-002)', async () => {
    api.getTool.mockResolvedValue(toolDetail())
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:demo-provider:shell-exec@1')
    await flushPromises()

    // A not-authorized consumer of the dangerous tool: the grant action
    // opens the reinforced dialogue.
    const panel = wrapper.find('.ds-side-panel')
    const reportingRow = panel.findAll('tbody tr').find((row) => row.text().includes('plugin:reporting'))!
    await findButton(reportingRow, 'Grant').trigger('click')
    await flushPromises()

    const dialog = wrapper.find('.tool-grant')
    expect(dialog.exists()).toBe(true)
    // The explicit reminder (CUI-604)…
    expect(dialog.text()).toContain('This tool is marked dangerous — invocations are always audited.')
    // …and the CONFIRM-002 typed confirmation: the simple confirmation is
    // refused — the confirm button rejects an untyped dialogue.
    const typed = dialog.find('input')
    expect(typed.exists()).toBe(true)
    const confirm = findButton(dialog, 'Grant access')
    expect(confirm.attributes('disabled')).toBeDefined()
    await confirm.trigger('click')
    expect(api.createGrant).not.toHaveBeenCalled()

    // The exact reference typed unlocks the decision — the flag travels
    // and the Core re-checks it server-side (CUI-1701).
    await typed.setValue('tool:demo-provider:shell-exec@1')
    expect(confirm.attributes('disabled')).toBeUndefined()
    await confirm.trigger('click')
    await flushPromises()
    expect(api.createGrant).toHaveBeenCalledWith(
      expect.objectContaining({
        consumer: 'plugin:reporting',
        capability: 'tool:demo-provider:shell-exec@1',
        dangerous_confirmed: true,
      }),
    )
  })

  it('routes a request-pending consumer through the request decision endpoint (CUI-804)', async () => {
    api.getTool.mockResolvedValue(toolDetail())
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:demo-provider:shell-exec@1')
    await flushPromises()

    const panel = wrapper.find('.ds-side-panel')
    const pendingRow = panel.findAll('tbody tr').find((row) => row.text().includes('plugin:summarizer'))!
    await findButton(pendingRow, 'Grant').trigger('click')
    await flushPromises()

    const dialog = wrapper.find('.tool-grant')
    await dialog.find('input').setValue('tool:demo-provider:shell-exec@1')
    await findButton(dialog, 'Grant access').trigger('click')
    await flushPromises()

    // The pending request decision goes through the dedicated endpoint with
    // the same server-checked confirmation flag.
    expect(api.grantAccessRequest).toHaveBeenCalledWith('req_9', { dangerousConfirmed: true })
    expect(api.createGrant).not.toHaveBeenCalled()
  })

  it('revokes through the simple confirmation announcing the immediate effect (CUI-802/PERM-005)', async () => {
    api.getTool.mockResolvedValue(toolDetail())
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:demo-provider:shell-exec@1')
    await flushPromises()

    const panel = wrapper.find('.ds-side-panel')
    await findButton(panel, 'Revoke…').trigger('click')
    await flushPromises()

    const dialog = wrapper.find('.ds-dialog')
    expect(dialog.exists()).toBe(true)
    expect(dialog.text()).toContain('plugin:ci-monitor')
    expect(dialog.text()).toContain('shell-exec')
    expect(dialog.text()).toContain('Takes effect immediately')

    await findButton(dialog, 'Revoke access').trigger('click')
    await flushPromises()

    expect(api.revokeGrant).toHaveBeenCalledWith('gr_1')
    expect(useToastStore().toasts.some((toast) => toast.level === 'success')).toBe(true)
  })

  it('shows the reverse per-plugin view with the recommendations and activates/removes (CUI-506)', async () => {
    const router = useRouterStore()
    const wrapper = await mounted()

    const pluginsTab = wrapper
      .findAll('.ds-segmented button')
      .find((button) => button.text().includes('Access by plugin'))
    expect(pluginsTab).toBeDefined()
    await pluginsTab!.trigger('click')
    await flushPromises()

    const text = wrapper.text()
    // The plugin consumer group is visible (CUI-106 cross-link).
    expect(text).toContain('CI Monitor')
    // The already-activated tool of the group.
    expect(text).toContain('tool:core:clock-now@1')

    // The recommended, not activated tool (CUI-506) with its risk badge.
    const recommended = wrapper.find('[data-recommended="tool:demo-provider:shell-exec@1"]')
    expect(recommended.exists()).toBe(true)
    expect(recommended.text()).toContain('dangerous')
    // The unregistered suggestion is visibly unactivatable.
    const gone = wrapper.find('[data-recommended="tool:demo-provider:gone@1"]')
    expect(gone.exists()).toBe(true)
    expect(gone.text()).toContain('Not registered by its provider')

    // Activation = the grant decision in one screen (CUI-506/803), the
    // dangerous reinforcement included.
    await findButton(recommended, 'Activate').trigger('click')
    await flushPromises()
    const dialog = wrapper.find('.tool-grant')
    expect(dialog.exists()).toBe(true)
    await dialog.find('input').setValue('tool:demo-provider:shell-exec@1')
    await findButton(dialog, 'Grant access').trigger('click')
    await flushPromises()
    expect(api.createGrant).toHaveBeenCalledWith(
      expect.objectContaining({
        consumer: 'plugin:ci-monitor',
        capability: 'tool:demo-provider:shell-exec@1',
        dangerous_confirmed: true,
      }),
    )

    // The cross-link to the plugin detail navigates (CUI-106).
    await wrapper
      .findAll('button')
      .filter((button) => button.text().includes('CI Monitor'))
      .find((button) => button.classes().includes('ds-ref__value--link'))!
      .trigger('click')
    expect(router.path).toBe('/plugins/ci-monitor')

    // Removal = the revocation confirmation naming consumer + tool.
    const group = wrapper.find('[data-plugin="ci-monitor"]')
    await findButton(group, 'Remove…').trigger('click')
    await flushPromises()
    const revokeDialog = wrapper.find('.ds-dialog')
    expect(revokeDialog.text()).toContain('tool:core:clock-now@1')
    await findButton(revokeDialog, 'Revoke access').trigger('click')
    await flushPromises()
    expect(api.revokeGrant).toHaveBeenCalledWith('gr_1')
  })

  it('surfaces a Core refusal as an explicit state (CUI-1703) without a double grant', async () => {
    api.getTool.mockResolvedValue(
      toolDetail({
        ...SAFE_TOOL,
        consumers: [consumer({ consumer: 'plugin:reporting', state: 'not_authorized', grant_id: null })],
      }),
    )
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:core:clock-now@1')
    await flushPromises()
    const panel = wrapper.find('.ds-side-panel')
    await findButton(panel, 'Grant').trigger('click')
    await flushPromises()

    // First attempt: the network failed mid-decision — no grant exists
    // server-side; the typed failure is an explicit error state (CUI-1703)
    // and the dialogue stays open for the retry.
    api.createGrant.mockRejectedValueOnce({ code: 'NETWORK', message: 'The Core is unreachable.' })
    await findButton(wrapper.find('.tool-grant'), 'Grant access').trigger('click')
    await flushPromises()
    expect(api.createGrant).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.tool-grant').exists()).toBe(true)
    expect(useToastStore().toasts.some((toast) => toast.level === 'error')).toBe(true)

    // Retry: a single grant is created — no duplicate (the duplicate pair
    // is refused 409 server-side, arch. 12 §6).
    await findButton(wrapper.find('.tool-grant'), 'Grant access').trigger('click')
    await flushPromises()
    expect(api.createGrant).toHaveBeenCalledTimes(2)
    expect(api.createGrant).toHaveBeenLastCalledWith(
      expect.objectContaining({ consumer: 'plugin:reporting' }),
    )
  })

  it('shows the dangerous refusal toast when the Core rejects the unconfirmed grant', async () => {
    api.getTool.mockResolvedValue(
      toolDetail({
        ...DANGEROUS_TOOL,
        consumers: [consumer({ consumer: 'plugin:reporting', state: 'not_authorized', grant_id: null })],
      }),
    )
    const wrapper = await mounted()

    await openDetail(wrapper, 'tool:demo-provider:shell-exec@1')
    await flushPromises()
    const panel = wrapper.find('.ds-side-panel')
    await findButton(panel, 'Grant').trigger('click')
    await flushPromises()

    // Even a UI-sent flag is re-checked: the Core refuses (here simulated
    // as the server 422 with the explicit marker) and the refusal surfaces
    // as an explicit state (CUI-1703).
    api.createGrant.mockRejectedValueOnce({
      code: 'VALIDATION_FAILED',
      message: 'The tool is marked dangerous.',
      details: { dangerous_confirmation_required: true },
    })
    const dialog = wrapper.find('.tool-grant')
    await dialog.find('input').setValue('tool:demo-provider:shell-exec@1')
    await findButton(dialog, 'Grant access').trigger('click')
    await flushPromises()

    expect(api.createGrant).toHaveBeenCalledTimes(1)
    expect(
      useToastStore().toasts.some((toast) => toast.message.includes('reinforced confirmation')),
    ).toBe(true)
  })

  it('renders the empty state and the native-absent hint when no tool exists', async () => {
    api.listTools.mockResolvedValue({ items: [], total: 0 })
    api.listToolRecommendations.mockResolvedValue({ items: [], total: 0 })
    api.listGrants.mockResolvedValue({ items: [], total: 0 })
    const wrapper = await mounted()

    expect(wrapper.text()).toContain('No tools available')
    expect(wrapper.text()).toContain('provider core) are absent')
  })
})
