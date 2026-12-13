/**
 * `/mcp` page controller (prompt 08-03, ui 10, CUI-1001..1006).
 *
 * Reads the MCP administration projection of the Core (exposure and
 * consumption kept separate, CUI-1001), follows the live session states on
 * `/api/core/events` (CONN-001..003) and owns the three confirmed writes of
 * the page (stop, reconnect, client revocation). A failed or lost source
 * never clears what is already displayed: the data is marked stale
 * (CONN-002) and the next GET reconciles it (DEC-T13).
 */
import { computed, ref } from 'vue'

import { mergeSessionState } from '@/services/mcp'
import type { McpEvent, McpEventSource } from '@/services/mcp-events'
import type { CoreEventsConnectionState } from '@/services/core-events'
import { CoreAdminApiClient } from '@/services/core-api'
import type {
  McpClient,
  McpClientRevoke,
  McpExposureDetail,
  McpOverview,
  McpServer,
  McpSessionAction,
} from '@/types/mcp'

/** Administration surface consumed by the page. */
export interface McpGatewayApi {
  getMcpOverview(): Promise<McpOverview>
  getMcpExposureDetail(pluginId: string): Promise<McpExposureDetail>
  stopMcpSession(pluginId: string, sessionId: string): Promise<McpSessionAction>
  reconnectMcpSession(pluginId: string, sessionId: string): Promise<McpSessionAction>
  revokeMcpClient(name: string): Promise<McpClientRevoke>
}

export interface UseMcpGatewayOptions {
  api?: McpGatewayApi
  events?: McpEventSource | null
}

/** GET reconciliation delay after a live signal (DEC-T13). */
const RECONCILE_DELAY_MS = 800

export function useMcpGateway(options: UseMcpGatewayOptions = {}) {
  const api: McpGatewayApi =
    options.api ??
    (new CoreAdminApiClient({ tokenProvider: () => null }) as unknown as McpGatewayApi)
  const events = options.events === undefined ? null : options.events

  const loading = ref(true)
  const loadFailed = ref(false)
  const stale = ref(false)
  const lastUpdatedAt = ref<string | null>(null)
  const connectionState = ref<CoreEventsConnectionState>('idle')

  const exposure = ref<McpOverview['exposure']>([])
  const servers = ref<McpServer[]>([])
  const clients = ref<McpClient[]>([])
  const errors = ref<McpOverview['errors']>([])
  const gatewayState = ref('unavailable')

  const detail = ref<McpExposureDetail | null>(null)
  const detailLoading = ref(false)
  const detailError = ref<string | null>(null)

  const busy = ref(false)
  const actionError = ref<string | null>(null)
  const actionMessage = ref<string | null>(null)

  let reconcileTimer: ReturnType<typeof setTimeout> | null = null
  let unsubscribe: (() => void) | null = null

  const isEmpty = computed(
    () =>
      !loading.value &&
      exposure.value.length === 0 &&
      servers.value.length === 0 &&
      clients.value.length === 0,
  )

  const gatewayConnection = computed(() => {
    if (loadFailed.value) return 'disconnected'
    if (loading.value) return 'reconnecting'
    return gatewayState.value === 'running' || gatewayState.value === 'available'
      ? 'connected'
      : gatewayState.value === 'unavailable'
        ? 'disconnected'
        : connectionState.value === 'open'
          ? 'connected'
          : 'disconnected'
  })

  function scheduleReconcile(): void {
    if (reconcileTimer !== null) clearTimeout(reconcileTimer)
    reconcileTimer = setTimeout(() => {
      reconcileTimer = null
      void load()
    }, RECONCILE_DELAY_MS)
  }

  function onEvent(event: McpEvent): void {
    if (event.type === 'session.state') {
      // Never drop a row on a disconnection: update it in place (CUI-1002).
      servers.value = mergeSessionState(servers.value, event)
    }
    if (event.type === 'provider.state') {
      servers.value = servers.value.map((row) =>
        row.plugin_id === event.pluginId ? { ...row, plugin_state: event.state } : row,
      )
    }
    scheduleReconcile()
  }

  function onConnectionState(state: CoreEventsConnectionState): void {
    connectionState.value = state
    // CONN-002: a lost link freezes the view as stale; it never empties it.
    // Before the first successful read there is nothing to mark stale (the
    // loading/error states already tell the truth).
    stale.value = state !== 'open' && lastUpdatedAt.value !== null
    if (state === 'open') scheduleReconcile()
  }

  async function load(): Promise<void> {
    loading.value = exposure.value.length === 0 && servers.value.length === 0
    try {
      const overview = await api.getMcpOverview()
      exposure.value = overview.exposure
      // CUI-1002: a stopped session is kept visible as disconnected; its
      // data is never cleared by the next reconciliation.
      const live = new Set(overview.servers.map((row) => row.session_id))
      const retained = servers.value
        .filter((row) => row.retained === true && !live.has(row.session_id))
        .map((row) => ({ ...row, state: 'disconnected' as const, pid: null }))
      servers.value = [...overview.servers, ...retained]
      clients.value = overview.clients
      errors.value = overview.errors
      gatewayState.value = overview.gateway_state
      lastUpdatedAt.value = new Date().toISOString()
      loadFailed.value = false
      // A successful GET proves the Core answered; the WS may still be down,
      // in which case the data stays marked stale until it reconnects.
      if (connectionState.value === 'open') stale.value = false
    } catch {
      // UX-010: previously loaded data stays visible; a first load shows
      // the Error State with its Retry action.
      loadFailed.value = true
    } finally {
      loading.value = false
    }
  }

  async function openExposure(pluginId: string): Promise<void> {
    detail.value = null
    detailError.value = null
    detailLoading.value = true
    try {
      detail.value = await api.getMcpExposureDetail(pluginId)
    } catch {
      detailError.value = 'detail'
    } finally {
      detailLoading.value = false
    }
  }

  function closeDetail(): void {
    detail.value = null
    detailError.value = null
  }

  async function run<T>(operation: () => Promise<T>): Promise<T | null> {
    busy.value = true
    actionError.value = null
    actionMessage.value = null
    try {
      const result = await operation()
      actionMessage.value = 'done'
      scheduleReconcile()
      return result
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : 'error'
      return null
    } finally {
      busy.value = false
    }
  }

  async function stopSession(pluginId: string, sessionId: string): Promise<boolean> {
    const result = await run(() => api.stopMcpSession(pluginId, sessionId))
    if (result === null) return false
    // CUI-1002: the row is kept, its state becomes disconnected.
    servers.value = servers.value.map((row) =>
      row.session_id === sessionId
        ? { ...row, state: 'disconnected', pid: null, retained: true }
        : row,
    )
    return true
  }

  async function reconnectSession(pluginId: string, sessionId: string): Promise<boolean> {
    const result = await run(() => api.reconnectMcpSession(pluginId, sessionId))
    if (result === null) return false
    servers.value = servers.value.map((row) =>
      row.session_id === sessionId ? { ...row, state: 'reconnecting' } : row,
    )
    return true
  }

  async function revokeClient(name: string): Promise<boolean> {
    const result = await run(() => api.revokeMcpClient(name))
    if (result === null) return false
    clients.value = clients.value.map((client) =>
      client.name === name ? result.client : client,
    )
    return true
  }

  function start(): void {
    if (events !== null) {
      unsubscribe = events.subscribe(onEvent)
      events.onResumeNeeded(scheduleReconcile)
      events.onConnectionState(onConnectionState)
    }
    void load()
  }

  function stop(): void {
    if (reconcileTimer !== null) {
      clearTimeout(reconcileTimer)
      reconcileTimer = null
    }
    if (unsubscribe !== null) {
      unsubscribe()
      unsubscribe = null
    }
  }

  return {
    loading,
    loadFailed,
    stale,
    lastUpdatedAt,
    connectionState,
    gatewayState,
    gatewayConnection,
    exposure,
    servers,
    clients,
    errors,
    detail,
    detailLoading,
    detailError,
    busy,
    actionError,
    actionMessage,
    isEmpty,
    load,
    openExposure,
    closeDetail,
    stopSession,
    reconnectSession,
    revokeClient,
    start,
    stop,
  }
}
