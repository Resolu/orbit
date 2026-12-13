/**
 * Prompt 07-03 — API gateway UI component tests (section 8).
 *
 * Covers: the routes table and its live state (CUI-901, canonical tooltip),
 * the manifest/registrations banner (CUI-902) with no inconsistent line,
 * the aggregated errors tab (CUI-903: canonical code, copyable request id,
 * never a stack trace inline, filters), discovery links + ARCH-004 reminder
 * (CUI-904), the named-key section (CUI-905: one-time secret, confirmed
 * revocation) and the failure paths (Error State + Retry, plugin removed).
 */

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ApiPage from '@/components/api/ApiPage.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type {
  ApiGatewayEvent,
  ApiGatewayEventHandler,
  ApiGatewayEventSource,
} from '@/services/api-gateway-events'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { ApiInventoryResponse, ApiKey, ApiKeyCreated } from '@/types/api-gateway'
import type { Grant, LogEntry, PluginDetail, PluginListItem } from '@/types/core-api'

const nowIso = '2026-12-12T10:00:00Z'

function pluginItem(overrides: Partial<PluginListItem> = {}): PluginListItem {
  return {
    plugin_id: 'github-connector',
    name: 'GitHub Connector',
    version: '1.0.0',
    state: 'active',
    cause: null,
    execution_mode: 'in-process',
    installed_at: nowIso,
    state_changed_at: nowIso,
    ...overrides,
  }
}

function inventory(): ApiInventoryResponse {
  return {
    plugins: [
      {
        plugin_id: 'github-connector',
        name: 'GitHub Connector',
        version: '1.0.0',
        state: 'active',
        execution_mode: 'in-process',
        apis: [
          {
            name: 'pulls',
            major: 1,
            version: '1.0.0',
            ref: 'api:github-connector:pulls@1',
            routes: [
              { method: 'GET', path: '/list', summary: 'List pulls' },
              { method: 'POST', path: '/sync', summary: 'Sync pulls' },
            ],
          },
        ],
      },
    ],
  }
}

function logEntry(overrides: Partial<LogEntry> = {}): LogEntry {
  return {
    id: 'log-1',
    ts: nowIso,
    level: 'error',
    logger: 'orbit.core.permissions.invocation',
    source: 'core',
    plugin_id: null,
    message: 'Capability api:github-connector:pulls@1 handler failed (GLOB-003)',
    correlation: { request_id: 'req_abc123' },
    fields: {},
    exception: 'Traceback (most recent call last):\n  secret stack detail',
    ...overrides,
  }
}

function keyOf(overrides: Partial<ApiKey> = {}): ApiKey {
  return {
    key_id: 'key_1',
    name: 'ci-runner',
    principal: 'http-client:ci-runner',
    state: 'active',
    created_at: nowIso,
    created_by: 'user',
    last_used_at: null,
    revoked_at: null,
    revoked_by: null,
    ...overrides,
  }
}

function grantOf(overrides: Partial<Grant> = {}): Grant {
  return {
    grant_id: 'gr_1',
    consumer: 'http-client:ci-runner',
    provider: 'github-connector',
    capability: 'api:github-connector:pulls@1',
    scope: {},
    state: 'active',
    granted_by: 'user',
    granted_at: nowIso,
    reason: '',
    suspended_at: null,
    restored_at: null,
    revoked_at: null,
    updated_at: nowIso,
    ...overrides,
  }
}

const api = {
  listPluginApis: vi.fn(),
  listPlugins: vi.fn(),
  getPlugin: vi.fn(),
  getPluginOpenApi: vi.fn(),
  listLogs: vi.fn(),
  listApiKeys: vi.fn(),
  createApiKey: vi.fn(),
  revokeApiKey: vi.fn(),
  listGrants: vi.fn(),
}

vi.mock('@/services/core-api', () => ({
  CoreAdminApiClient: class {
    listPluginApis = api.listPluginApis
    listPlugins = api.listPlugins
    getPlugin = api.getPlugin
    getPluginOpenApi = api.getPluginOpenApi
    listLogs = api.listLogs
    listApiKeys = api.listApiKeys
    createApiKey = api.createApiKey
    revokeApiKey = api.revokeApiKey
    listGrants = api.listGrants
  },
  CoreApiError: class extends Error {
    code = 'INTERNAL'
  },
}))

function fakeEventSource(): { source: ApiGatewayEventSource; emit: (event: ApiGatewayEvent) => void } {
  const handlers = new Set<ApiGatewayEventHandler>()
  return {
    source: {
      subscribe(handler: ApiGatewayEventHandler): () => void {
        handlers.add(handler)
        return () => {
          handlers.delete(handler)
        }
      },
      onResumeNeeded(): void {
        /* unused in these scenarios */
      },
    },
    emit(event: ApiGatewayEvent): void {
      for (const handler of handlers) handler(event)
    },
  }
}

async function mounted(props: Record<string, unknown> = {}) {
  const wrapper = mount(ApiPage, {
    props: { eventSource: null, ...props },
    attachTo: document.body,
  })
  await flushPromises()
  await flushPromises()
  return wrapper
}

function rowByText(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('tbody tr').find((row) => row.text().includes(text))
}

describe('ApiPage (07-03)', () => {
  beforeEach(() => {
    useNavigationStore().$patch({ pendingPermissionRequests: 0 })
    window.history.replaceState({}, '', '/')
    useRouterStore().syncFromLocation()
    api.listPluginApis.mockReset().mockResolvedValue(inventory())
    api.listPlugins.mockReset().mockResolvedValue({
      items: [pluginItem()],
      total: 1,
      next_cursor: null,
    })
    api.getPlugin.mockReset()
    api.getPluginOpenApi.mockReset().mockResolvedValue({
      paths: {
        '/api/plugins/github-connector/pulls/v1/list': {
          get: {
            requestBody: { content: { 'application/json': { schema: { type: 'object' } } } },
            responses: { '200': { content: { 'application/json': { schema: { type: 'object' } } } } },
          },
        },
      },
    })
    api.listLogs.mockReset().mockResolvedValue({
      items: [logEntry()],
      total: 1,
      truncated: false,
      sources: ['core'],
      retention_days: 14,
    })
    api.listApiKeys.mockReset().mockResolvedValue({ items: [keyOf()], total: 1 })
    api.listGrants.mockReset().mockResolvedValue({ items: [grantOf()], total: 1 })
    api.createApiKey.mockReset()
    api.revokeApiKey.mockReset().mockResolvedValue(keyOf({ state: 'revoked', revoked_at: nowIso, revoked_by: 'user' }))
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('lists the routes and follows the provider state live with the canonical code tooltip', async () => {
    const events = fakeEventSource()
    const wrapper = await mounted({ eventSource: events.source })

    const row = rowByText(wrapper, '/api/plugins/github-connector/pulls/v1/sync')
    expect(row, 'route row').toBeDefined()
    expect(row!.text()).toContain('POST')
    expect(row!.text()).toContain('v1')
    expect(row!.text()).toContain('active')

    // CUI-901: the state is derived from the plugin state, updated live.
    events.emit({ type: 'provider.state', pluginId: 'github-connector', state: 'paused' })
    await flushPromises()

    const downRow = rowByText(wrapper, '/api/plugins/github-connector/pulls/v1/sync')
    expect(downRow!.text()).toContain('down')
    const tooltip = wrapper
      .findAllComponents(DsTooltip)
      .find((tip) => String(tip.props('label')).includes('PLUGIN_INACTIVE'))
    expect(tooltip, 'canonical tooltip').toBeDefined()
  })

  it('shows a manifest/registrations banner and never an inconsistent route line', async () => {
    api.listPlugins.mockResolvedValue({
      items: [pluginItem(), pluginItem({ plugin_id: 'broken-plugin', name: 'Broken', state: 'failed' })],
      total: 2,
      next_cursor: null,
    })
    api.getPlugin.mockResolvedValue({
      plugin_id: 'broken-plugin',
      name: 'Broken',
      state: 'failed',
      active_registrations: [],
      manifest: { capabilities: [{ kind: 'api', name: 'report', description: null }] },
    } as unknown as PluginDetail)

    const wrapper = await mounted()

    const banner = wrapper.find('[data-testid="api-inconsistency"]')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('Broken')
    expect(banner.text()).toContain('api:broken-plugin:report')
    expect(wrapper.findAll('tbody tr').some((row) => row.text().includes('broken-plugin'))).toBe(false)
  })

  it('aggregates API errors with canonical code, copyable request id and collapsed technical details', async () => {
    const wrapper = await mounted()

    const errorsTab = wrapper.findAll('button').find((button) => button.text().startsWith('Recent errors'))
    expect(errorsTab).toBeDefined()
    await errorsTab!.trigger('click')
    await flushPromises()

    const row = rowByText(wrapper, 'PLUGIN_ERROR')
    expect(row, 'error row').toBeDefined()
    expect(row!.text()).toContain('req_abc123')
    expect(row!.text()).toContain('api:github-connector:pulls@1')
    // CUI-903/ERR-003: the raw exception is not rendered until expanded.
    expect(row!.text()).not.toContain('secret stack detail')

    const technical = row!.findAll('button').find((button) => button.text() === 'Technical details')
    expect(technical).toBeDefined()
    await technical!.trigger('click')
    expect(row!.text()).toContain('secret stack detail')

    // Filters: by code.
    const selects = wrapper.findAll('[role="combobox"]')
    await selects[0]!.trigger('click')
    const option = wrapper.findAll('[role="option"]').find((entry) => entry.text() === 'PLUGIN_ERROR')
    await option!.trigger('click')
    await flushPromises()
    expect(rowByText(wrapper, 'PLUGIN_ERROR')).toBeDefined()
  })

  it('exposes the discovery links with the explicit ARCH-004 reminder', async () => {
    const wrapper = await mounted()

    const discoveryTab = wrapper.findAll('button').find((button) => button.text() === 'Discovery')
    await discoveryTab!.trigger('click')
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('/api/core/openapi.json')
    expect(text).toContain('/api/plugins')
    expect(text).toContain('/api/plugins/github-connector/openapi.json')
    expect(text).toContain('The inventory is public — invocation is still authorized by a grant.')
  })

  it('manages named keys: one-time secret reveal then confirmed revocation', async () => {
    const created: ApiKeyCreated = { ...keyOf({ key_id: 'key_2', name: 'deploy' }), secret: 'sk_super_secret' }
    api.createApiKey.mockResolvedValue(created)
    const wrapper = await mounted()

    const discoveryTab = wrapper.findAll('button').find((button) => button.text() === 'Discovery')
    await discoveryTab!.trigger('click')
    await flushPromises()

    // Existing key with its metadata.
    expect(wrapper.text()).toContain('ci-runner')
    expect(wrapper.text()).toContain('http-client:ci-runner')

    // Creation: the secret is revealed once.
    const input = wrapper.find('input[type="text"], input:not([type])')
    await input.setValue('deploy')
    const create = wrapper.findAll('button').find((button) => button.text() === 'Create key')
    await create!.trigger('click')
    await flushPromises()
    expect(api.createApiKey).toHaveBeenCalledWith('deploy')
    const reveal = wrapper.find('[data-testid="api-key-secret"]')
    expect(reveal.exists()).toBe(true)
    expect(reveal.text()).toContain('sk_super_secret')

    // Dismissing the reveal removes the secret for good.
    const dismiss = wrapper.findAll('button').find((button) => button.text() === 'I copied the secret')
    await dismiss!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('sk_super_secret')

    // Revocation: confirmed, then applied (scoped to the existing key row).
    const keyRow = wrapper.find('[data-key="key_1"]')
    const revoke = keyRow.findAll('button').find((button) => button.text() === 'Revoke…')
    await revoke!.trigger('click')
    const dialog = wrapper.find('.ds-dialog')
    expect(dialog.exists()).toBe(true)
    expect(dialog.text()).toContain('ci-runner')
    const confirm = dialog.findAll('button').find((button) => button.text() === 'Revoke key')
    await confirm!.trigger('click')
    await flushPromises()
    expect(api.revokeApiKey).toHaveBeenCalledWith('key_1')
    expect(wrapper.text()).toContain('revoked')
  })

  it('shows the Error State with Retry when the endpoints are unavailable', async () => {
    api.listPluginApis.mockRejectedValueOnce(new Error('boom'))
    const wrapper = await mounted()

    expect(wrapper.text()).toContain('The API gateway data could not be loaded')
    const retry = wrapper.findAll('button').find((button) => button.text() === 'Retry')
    expect(retry).toBeDefined()

    api.listPluginApis.mockResolvedValue(inventory())
    await retry!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(rowByText(wrapper, '/api/plugins/github-connector/pulls/v1/list')).toBeDefined()
  })

  it('drops the rows of a plugin removed from the registry', async () => {
    const wrapper = await mounted()
    expect(rowByText(wrapper, '/api/plugins/github-connector/pulls/v1/list')).toBeDefined()

    api.listPlugins.mockResolvedValue({ items: [], total: 0, next_cursor: null })
    api.listPluginApis.mockResolvedValue({ plugins: [] })
    const refresh = wrapper.findAll('button').find((button) => button.text() === 'Refresh')
    await refresh!.trigger('click')
    await flushPromises()
    await flushPromises()

    expect(rowByText(wrapper, '/api/plugins/github-connector/pulls/v1/list')).toBeUndefined()
  })
})
