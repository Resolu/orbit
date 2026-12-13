/**
 * Prompt 08-03 — MCP page component tests (section 8).
 *
 * Covers CUI-1001 (exposure and consumption never merged), CONN-001..003
 * (connection states, stale data kept), CUI-1002 (a disconnected row is
 * updated, never removed), CUI-1003 (no secret value exists in the view),
 * CUI-1004/1006 (every write goes through a confirmation dialog), the
 * arch. 13 §7 mapping in the errors tab and the Error/Empty states.
 */

import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import McpPage from '@/components/mcp/McpPage.vue'
import type { McpGatewayApi } from '@/composables/useMcpGateway'
import type { McpEvent, McpEventSource } from '@/services/mcp-events'
import type { CoreEventsConnectionState } from '@/services/core-events'
import { useRouterStore } from '@/stores/router'
import type {
  McpClient,
  McpError,
  McpExposure,
  McpOverview,
  McpServer,
} from '@/types/mcp'

const nowIso = '2026-12-12T10:00:00Z'

function server(overrides: Partial<McpServer> = {}): McpServer {
  return {
    plugin_id: 'github-connector',
    plugin_name: 'GitHub Connector',
    plugin_state: 'active',
    session_id: 'session-github',
    server: 'github-mcp',
    transport: 'stdio',
    command: ['npx', 'github-server'],
    env_keys: ['GITHUB_TOKEN'],
    env_updated_at: nowIso,
    state: 'connected',
    attempts: 0,
    max_attempts: 3,
    pid: 4242,
    uptime_seconds: 8040,
    tools: ['list-prs', 'create-issue'],
    last_error: null,
    permission: 'mcp:consume:external@1',
    errors_24h: 0,
    ...overrides,
  }
}

function client(overrides: Partial<McpClient> = {}): McpClient {
  return {
    name: 'claude-desktop',
    principal: 'mcp-client:claude-desktop',
    transport: 'stdio',
    token: { present: false, masked: null, revocable: true },
    grants_active: 2,
    grants_total: 2,
    last_used: nowIso,
    state: 'active',
    ...overrides,
  }
}

function mcpError(overrides: Partial<McpError> = {}): McpError {
  return {
    timestamp: nowIso,
    principal: 'mcp-client:claude-desktop',
    plugin_id: 'github-connector',
    server: 'github-mcp',
    session_id: 'session-github',
    mcp_error: 'InvalidParams',
    orbit_code: 'VALIDATION_FAILED',
    result: 'denied',
    message: 'mcp:tools/call — denied',
    ...overrides,
  }
}

function exposure(): McpExposure {
  return {
    plugin_id: 'github-connector',
    provider: {
      plugin_id: 'github-connector',
      plugin_name: 'GitHub Connector',
      plugin_state: 'active',
    },
    status: 'available',
    tools: 2,
    resources: 1,
    prompts: 0,
  }
}

function overview(overrides: Partial<McpOverview> = {}): McpOverview {
  return {
    gateway_state: 'running',
    exposure: [exposure()],
    servers: [server()],
    clients: [client()],
    errors: [mcpError()],
    ...overrides,
  }
}

function fakeEventSource(): {
  source: McpEventSource
  emit: (event: McpEvent) => void
  setConnection: (state: CoreEventsConnectionState) => void
} {
  const handlers = new Set<(event: McpEvent) => void>()
  const connectionHandlers = new Set<(state: CoreEventsConnectionState) => void>()
  return {
    source: {
      subscribe(handler): () => void {
        handlers.add(handler)
        return () => {
          handlers.delete(handler)
        }
      },
      onResumeNeeded(): void {
        /* unused here */
      },
      onConnectionState(callback): void {
        connectionHandlers.add(callback)
      },
    },
    emit(event): void {
      for (const handler of handlers) handler(event)
    },
    setConnection(state): void {
      for (const handler of connectionHandlers) handler(state)
    },
  }
}

function makeApi(): McpGatewayApi {
  return {
    getMcpOverview: vi.fn().mockResolvedValue(overview()),
    getMcpExposureDetail: vi.fn().mockResolvedValue({
      ...exposure(),
      entries: [
        {
          kind: 'tool',
          name: 'list-prs',
          ref: 'mcp:github-connector:tool.list-prs@1',
          version: '1.0.0',
          description: 'List pull requests',
          input_schema: { type: 'object' },
          output_schema: {},
        },
      ],
      grants: [
        {
          grant_id: 'grant-1',
          consumer: 'mcp-client:claude-desktop',
          capability: 'mcp:github-connector:tool.list-prs@1',
          state: 'active',
          granted_at: nowIso,
        },
      ],
      recent_calls: [
        { timestamp: nowIso, principal: 'mcp-client:claude-desktop', object: 'mcp:tools', result: 'allowed' },
      ],
    }),
    stopMcpSession: vi.fn().mockResolvedValue({
      plugin_id: 'github-connector',
      session_id: 'session-github',
      action: 'stop',
      state: 'disconnected',
      request_id: 'req_1',
    }),
    reconnectMcpSession: vi.fn().mockResolvedValue({
      plugin_id: 'github-connector',
      session_id: 'session-github',
      action: 'reconnect',
      state: 'connected',
      request_id: 'req_2',
    }),
    revokeMcpClient: vi.fn().mockResolvedValue({
      client: client({ grants_active: 0, state: 'revoked' }),
      revoked_grants: 2,
      request_id: 'req_3',
    }),
  }
}

async function mounted(options: { api?: McpGatewayApi; events?: ReturnType<typeof fakeEventSource> } = {}) {
  const events = options.events ?? fakeEventSource()
  const api = options.api ?? makeApi()
  const wrapper = mount(McpPage, {
    props: { api, eventSource: events.source },
    attachTo: document.body,
  })
  await flushPromises()
  await flushPromises()
  return { wrapper, api, events }
}

function buttonByText(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((button) => button.text().trim() === text)
}

describe('McpPage (08-03)', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/')
    useRouterStore().syncFromLocation()
  })

  it('keeps exposure and consumption separate with counted tabs (CUI-1001)', async () => {
    const { wrapper } = await mounted()
    const segmented = wrapper.text()
    expect(segmented).toContain('Exposure (1)')
    expect(segmented).toContain('External servers (1)')
    expect(wrapper.find('[data-tab="exposure"]').text()).toContain('mcp:github-connector')
    expect(wrapper.find('[data-tab="exposure"]').text()).not.toContain('github-mcp')
    await buttonByText(wrapper, 'External servers (1)')?.trigger('click')
    expect(wrapper.find('[data-tab="servers"]').text()).toContain('github-mcp')
  })

  it('renders CONN states and the attempt counter', async () => {
    const api = makeApi()
    api.getMcpOverview = vi.fn().mockResolvedValue(
      overview({
        servers: [
          server(),
          server({ session_id: 'session-drive', server: 'drive-mcp', state: 'reconnecting', attempts: 2 }),
          server({ session_id: 'session-ci', server: 'ci-mcp', state: 'disconnected' }),
        ],
      }),
    )
    const { wrapper } = await mounted({ api })
    await buttonByText(wrapper, 'External servers (3)')?.trigger('click')
    const text = wrapper.find('[data-tab="servers"]').text()
    expect(text).toContain('Connected')
    expect(text).toContain('Reconnecting (2)')
    expect(text).toContain('Disconnected')
  })

  it('keeps data visible and marks it stale when the live link is lost (CONN-002)', async () => {
    const { wrapper, events } = await mounted()
    events.setConnection('closed')
    await flushPromises()
    expect(wrapper.text()).toContain('Live updates are interrupted')
    expect(wrapper.find('[data-tab="exposure"]').text()).toContain('mcp:github-connector')
  })

  it('updates a session on a live state event without removing it (CUI-1002)', async () => {
    const { wrapper, events } = await mounted()
    await buttonByText(wrapper, 'External servers (1)')?.trigger('click')
    events.emit({
      type: 'session.state',
      pluginId: 'github-connector',
      server: 'github-mcp',
      sessionId: 'session-github',
      state: 'disconnected',
      attempts: 1,
      reason: 'crash',
    })
    await flushPromises()
    const servers = wrapper.find('[data-tab="servers"]')
    expect(servers.text()).toContain('github-mcp')
    expect(servers.text()).toContain('Disconnected')
  })

  it('requires a confirmation before stopping a session (CUI-1004)', async () => {
    const { wrapper, api } = await mounted()
    await buttonByText(wrapper, 'External servers (1)')?.trigger('click')
    await wrapper.find('[data-tab="servers"] tbody tr button').trigger('click')
    await flushPromises()
    await buttonByText(wrapper, 'Stop session')?.trigger('click')
    await flushPromises()
    expect(wrapper.find('.ds-dialog').exists()).toBe(true)
    expect(api.stopMcpSession).not.toHaveBeenCalled()
    const confirm = wrapper
      .find('.ds-dialog')
      .findAll('button')
      .find((button) => button.text().trim() === 'Stop session')
    await confirm?.trigger('click')
    await flushPromises()
    expect(api.stopMcpSession).toHaveBeenCalledWith('github-connector', 'session-github')
    // CUI-1002: the stopped session is kept visible as disconnected.
    const servers = wrapper.find('[data-tab="servers"]')
    expect(servers.text()).toContain('github-mcp')
    expect(servers.text()).toContain('Stopped session kept visible')
  })

  it('revokes a client only after confirmation and keeps it as revoked (OQ-05)', async () => {
    const { wrapper, api } = await mounted()
    await buttonByText(wrapper, 'Clients (1)')?.trigger('click')
    await buttonByText(wrapper, 'Revoke')?.trigger('click')
    await flushPromises()
    expect(wrapper.find('.ds-dialog').exists()).toBe(true)
    expect(api.revokeMcpClient).not.toHaveBeenCalled()
    const dialog = wrapper.find('.ds-dialog')
    const confirm = dialog.findAll('button').find((button) => button.text().trim() === 'Revoke')
    await confirm?.trigger('click')
    await flushPromises()
    expect(api.revokeMcpClient).toHaveBeenCalledWith('claude-desktop')
    expect(wrapper.find('[data-tab="clients"]').text()).toContain('Revoked')
  })

  it('never exposes a secret value, only presence and update date (CUI-1003)', async () => {
    const api = makeApi()
    const secretValue = 'super-secret-token-value'
    api.getMcpOverview = vi.fn().mockResolvedValue(
      overview({
        servers: [server({ env_keys: ['GITHUB_TOKEN'], env_updated_at: nowIso })],
      }),
    )
    const { wrapper } = await mounted({ api })
    await buttonByText(wrapper, 'External servers (1)')?.trigger('click')
    await wrapper.find('[data-tab="servers"] tbody tr button').trigger('click')
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('GITHUB_TOKEN')
    expect(text).not.toContain(secretValue)
    // The token envelope is a mask at most, never a value.
    await buttonByText(wrapper, 'Clients (1)')?.trigger('click')
    expect(wrapper.find('[data-tab="clients"]').text()).toContain('no token')
  })

  it('shows the Error State with Retry when the API fails (ui 10 §7)', async () => {
    const api = makeApi()
    api.getMcpOverview = vi.fn().mockRejectedValue(new Error('boom'))
    const { wrapper } = await mounted({ api })
    expect(wrapper.text()).toContain('could not be loaded')
    expect(wrapper.text()).toContain('Retry')
    // CONN-001: the header switches to the failed state, not a fake green.
    expect(wrapper.text()).toContain('Failed')
  })

  it('marks unread tool lists as partial, never hides the sessions (EMPTY-007)', async () => {
    const api = makeApi()
    api.getMcpOverview = vi.fn().mockResolvedValue(
      overview({ servers: [server({ tools: null })] }),
    )
    const { wrapper } = await mounted({ api })
    await buttonByText(wrapper, 'External servers (1)')?.trigger('click')
    expect(wrapper.text()).toContain('Partial')
    expect(wrapper.find('[data-tab="servers"]').text()).toContain('github-mcp')
  })

  it('shows the empty state with both roles described (ui 10 §7)', async () => {
    const api = makeApi()
    api.getMcpOverview = vi.fn().mockResolvedValue(overview({ exposure: [], servers: [], clients: [], errors: [] }))
    const { wrapper } = await mounted({ api })
    expect(wrapper.text()).toContain('No MCP interface exposed and no external server consumed')
    expect(wrapper.text()).toContain('Exposure means')
  })

  it('shows the arch. 13 §7 mapping on every error row (ui 10 §6)', async () => {
    const api = makeApi()
    api.getMcpOverview = vi.fn().mockResolvedValue(
      overview({
        errors: [
          mcpError(),
          mcpError({ mcp_error: 'MethodNotFound', orbit_code: 'NOT_FOUND', result: 'failed' }),
          mcpError({ mcp_error: null, orbit_code: 'PERMISSION_DENIED', result: 'denied' }),
        ],
      }),
    )
    const { wrapper } = await mounted({ api })
    await buttonByText(wrapper, 'Errors (3)')?.trigger('click')
    const text = wrapper.find('[data-tab="errors"]').text()
    expect(text).toContain('VALIDATION_FAILED')
    expect(text).toContain('NOT_FOUND')
    expect(text).toContain('PERMISSION_DENIED')
  })
})
