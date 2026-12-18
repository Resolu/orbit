/**
 * Notification centre state (prompt 09-03, ui 13, CUI-1301..1318).
 *
 * One source of truth for the bell panel, the `/notifications` page, the
 * critical-request modal and the toast policy:
 *
 * - reads/writes go through the administration API of 09-01/09-02; the Core
 *   owns every transition (CUI-1310) and the UI never executes an action
 *   (CUI-1308);
 * - live changes arrive from `/api/core/events`; a lost link only marks the
 *   data stale, it is never cleared (CONN-002, CUI-1304);
 * - a notification is always rendered as data: plain text, no markup
 *   (CUI-1302).
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { translate } from '@/i18n'
import { CoreAdminApiClient, CoreApiError } from '@/services/core-api'
import type { NotificationEvent } from '@/services/notification-events'
import {
  groupByDay as groupByDayItems,
  matchesQuery,
  opensCriticalModal,
  producesToast,
  requestsToCsv,
  resolveTarget,
  secondsUntil,
  targetReference,
  type TargetResolution,
} from '@/services/notifications'
import { readUiPreferences, type UiPreferences } from '@/services/ui-preferences'
import { useNavigationStore } from '@/stores/navigation'
import { useToastStore } from '@/stores/toasts'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import type {
  ActionRequest,
  AppNotification,
  NotificationFilters,
  NotificationPriority,
} from '@/types/notifications'

export type NotificationConnection = 'connected' | 'disconnected' | 'reconnecting'

const EMPTY_FILTERS: NotificationFilters = {
  category: '',
  level: '',
  priority: '',
  source: '',
  requestState: '',
  query: '',
}

function errorMessage(error: unknown): string {
  if (error instanceof CoreApiError) {
    return error.requestId ? `${error.message} (${error.requestId})` : error.message
  }
  return error instanceof Error ? error.message : String(error)
}

function fromCreatedPayload(payload: {
  notification_id: string
  source: string
  category: string
  level: string
  priority: string
  title: string
  body: string
  request_state: string | null
  channels: string[]
  aggregation_count: number
  read: boolean
  created_at: string
}): AppNotification {
  return {
    id: payload.notification_id,
    source: payload.source,
    category: payload.category,
    level: payload.level,
    priority: payload.priority,
    title: payload.title,
    body: payload.body,
    actions: [],
    request_state: payload.request_state,
    context: {},
    read: payload.read,
    created_at: payload.created_at,
    read_at: null,
    answered_at: null,
    answered_by: null,
    expires_at: null,
    channels: payload.channels,
    aggregation_key: null,
    aggregation_count: payload.aggregation_count,
    aggregation_started_at: null,
  }
}

/** Optional sound (13 §6): off by default, never a hard dependency. */
export function playNotificationSound(): void {
  try {
    const Context =
      (globalThis as unknown as { AudioContext?: typeof AudioContext }).AudioContext ??
      (globalThis as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (Context === undefined) return
    const context = new Context()
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    oscillator.frequency.value = 880
    gain.gain.value = 0.04
    oscillator.connect(gain)
    gain.connect(context.destination)
    oscillator.start()
    oscillator.stop(context.currentTime + 0.08)
  } catch {
    // Sound is an optional enhancement: a blocked AudioContext is ignored.
  }
}

export const useNotificationsStore = defineStore('notifications', () => {
  const client = new CoreAdminApiClient({ tokenProvider: () => null })
  const toasts = useToastStore()
  const navigation = useNavigationStore()
  const viewPermissions = useViewPermissionsStore()

  const items = ref<AppNotification[]>([])
  const nextCursor = ref<string | null>(null)
  const unreadCount = ref(0)
  const pendingCriticalRequests = ref(0)
  const loading = ref(false)
  const loadingMore = ref(false)
  const loadError = ref<string | null>(null)
  const connection = ref<NotificationConnection>('connected')
  const panelOpen = ref(false)
  const unreadOnly = ref(false)
  const filters = ref<NotificationFilters>({ ...EMPTY_FILTERS })
  const preferences = ref<UiPreferences>(readUiPreferences())
  /** Local consultation only: "Vider" never touches the persisted history. */
  const dismissed = ref<string[]>([])
  const requests = ref<Record<string, ActionRequest>>({})
  const criticalQueue = ref<string[]>([])
  const responding = ref<Record<string, boolean>>({})
  const responseError = ref<string | null>(null)
  const exporting = ref(false)

  const dismissedSet = computed(() => new Set(dismissed.value))

  /** Panel list: local consultation + client-side search (CUI-1305). */
  const panelItems = computed(() =>
    items.value.filter(
      (item) => !dismissedSet.value.has(item.id) && matchesQuery(item, filters.value.query),
    ),
  )

  /** Page list: the full history (the search is a server-agnostic filter). */
  const pageItems = computed(() =>
    items.value.filter((item) => matchesQuery(item, filters.value.query)),
  )

  const hasUnread = computed(() => unreadCount.value > 0)
  const badgeCount = computed(() => unreadCount.value)
  const hasCriticalRequest = computed(() => pendingCriticalRequests.value > 0)
  const isEmpty = computed(() => !loading.value && items.value.length === 0)
  const partial = computed(() => loadError.value !== null && items.value.length > 0)

  const groupedPanel = computed(() =>
    groupByDayItems(panelItems.value, preferences.value.notificationsGroupByDay),
  )
  const groupedPage = computed(() =>
    groupByDayItems(pageItems.value, preferences.value.notificationsGroupByDay),
  )

  const currentCritical = computed<AppNotification | null>(() => {
    for (const id of criticalQueue.value) {
      const notification = items.value.find((item) => item.id === id)
      if (notification !== undefined && notification.request_state === 'pending') {
        return notification
      }
    }
    return null
  })

  const currentCriticalRequest = computed<ActionRequest | null>(() => {
    const notification = currentCritical.value
    if (notification === null) return null
    return requests.value[notification.id] ?? null
  })

  const sources = computed(() => {
    const unique = new Set(items.value.map((item) => item.source))
    return [...unique].sort()
  })

  function refreshPreferences(): void {
    preferences.value = readUiPreferences()
  }

  function sourceEnabled(source: string): boolean {
    return !preferences.value.notificationDisabledSources.includes(source)
  }

  // ------------------------------------------------------------ toasts ---

  /**
   * CUI-1306/1307: `low` never toasts, `normal` uses the standard duration,
   * `critical` is persistent. A disabled source and the per-level switches
   * only affect the toast channel, never the centre (13 §6).
   */
  function presentToast(notification: AppNotification): void {
    if (!producesToast(notification.priority)) return
    if (!sourceEnabled(notification.source)) return
    const critical = notification.priority === 'critical'
    if (!critical) {
      const level = notification.level
      if (level === 'info' || level === 'success' || level === 'warning' || level === 'error') {
        if (!preferences.value.toastLevels[level]) return
      }
    }
    if (preferences.value.notificationSound) playNotificationSound()
    toasts.show({
      level: critical ? 'error' : (notification.level as 'info' | 'success' | 'warning' | 'error'),
      title: notification.title,
      message: notification.body || notification.title,
      critical,
    })
  }

  /**
   * 15-05 — present an informative notification pushed by a plugin web view.
   *
   * The source is injected here (`plugin:<id>`), never accepted from the
   * iframe (CUI-1301). The Core NotificationCenter has no creation HTTP route
   * yet, so this entry is presented locally (bell list + toast policy) and is
   * not persisted; a Core route would replace this adapter without changing
   * the bridge contract.
   */
  function ingestBridgeNotification(input: {
    pluginId: string
    title: string
    body: string
    level?: 'info' | 'success' | 'warning' | 'error'
    category?: string
  }): { notification_id: string } {
    const id =
      typeof globalThis.crypto?.randomUUID === 'function'
        ? `bridge_${globalThis.crypto.randomUUID()}`
        : `bridge_${Date.now().toString(36)}_${Math.floor(Math.random() * 1e9).toString(36)}`
    const notification: AppNotification = {
      id,
      source: `plugin:${input.pluginId}`,
      category: input.category ?? 'informative',
      level: input.level ?? 'info',
      priority: 'normal',
      title: input.title,
      body: input.body,
      actions: [],
      request_state: null,
      context: {},
      read: false,
      created_at: new Date().toISOString(),
      read_at: null,
      answered_at: null,
      answered_by: null,
      expires_at: null,
      channels: [],
      aggregation_key: null,
      aggregation_count: 1,
      aggregation_started_at: null,
    }
    items.value = [notification, ...items.value]
    unreadCount.value += 1
    presentToast(notification)
    return { notification_id: id }
  }

  // ------------------------------------------------------------ loading ---

  async function load(reset = true): Promise<void> {
    if (reset) {
      loading.value = true
      loadError.value = null
    } else {
      if (nextCursor.value === null) return
      loadingMore.value = true
    }
    refreshPreferences()
    try {
      const response = await client.listNotifications({
        category: filters.value.category || undefined,
        level: filters.value.level || undefined,
        priority: filters.value.priority || undefined,
        source: filters.value.source || undefined,
        requestState: filters.value.requestState || undefined,
        read: unreadOnly.value ? false : undefined,
        limit: 50,
        cursor: reset ? undefined : (nextCursor.value ?? undefined),
      })
      items.value = reset ? response.items : [...items.value, ...response.items]
      nextCursor.value = response.next_cursor
      unreadCount.value = response.unread_count
      pendingCriticalRequests.value = response.pending_critical_requests
      loadError.value = null
      if (reset) void hydrateRequestDetails()
    } catch (error) {
      loadError.value = errorMessage(error)
    } finally {
      loading.value = false
      loadingMore.value = false
    }
  }

  async function refreshCounters(): Promise<void> {
    try {
      const counters = await client.getNotificationCounters()
      unreadCount.value = counters.unread_count
      pendingCriticalRequests.value = counters.pending_critical_requests
    } catch {
      // Best-effort: the badge keeps its last known value (never cleared).
    }
  }

  async function loadRequests(): Promise<void> {
    try {
      const response = await client.listActionRequests({ state: 'pending', limit: 200 })
      for (const request of response.items) {
        requests.value = { ...requests.value, [request.request_id]: request }
      }
    } catch {
      // The panel and history remain usable without the request detail.
    }
  }

  async function openPanel(): Promise<void> {
    panelOpen.value = true
    refreshPreferences()
    if (items.value.length === 0) await load()
    void hydrateRequestDetails()
  }

  function closePanel(): void {
    panelOpen.value = false
  }

  function setUnreadOnly(value: boolean): void {
    unreadOnly.value = value
    void load()
  }

  function setFilters(partial: Partial<NotificationFilters>): void {
    filters.value = { ...filters.value, ...partial }
  }

  // -------------------------------------------------------------- reads ---

  async function markRead(notificationId: string): Promise<void> {
    const current = items.value.find((item) => item.id === notificationId)
    if (current === undefined || current.read) return
    // Optimistic local update; the Core answer is authoritative.
    items.value = items.value.map((item) =>
      item.id === notificationId ? { ...item, read: true } : item,
    )
    unreadCount.value = Math.max(0, unreadCount.value - 1)
    try {
      const response = await client.markNotificationRead(notificationId)
      items.value = items.value.map((item) =>
        item.id === notificationId ? response.notification : item,
      )
      unreadCount.value = response.unread_count
    } catch {
      void refreshCounters()
    }
  }

  async function markAllRead(): Promise<void> {
    try {
      const response = await client.markAllNotificationsRead()
      const marked = new Set(response.marked)
      items.value = items.value.map((item) =>
        marked.has(item.id) ? { ...item, read: true } : item,
      )
      unreadCount.value = response.unread_count
    } catch (error) {
      loadError.value = errorMessage(error)
    }
  }

  /** CUI-1304: empties the local consultation only, the history persists. */
  function clearConsultation(): void {
    dismissed.value = [...new Set([...dismissed.value, ...panelItems.value.map((item) => item.id)])]
  }

  // ------------------------------------------------------------- events ---

  function applyEvent(event: NotificationEvent): void {
    if (event.type === 'created') {
      const payload = event.payload
      if (!items.value.some((item) => item.id === payload.notification_id)) {
        const notification = fromCreatedPayload(payload)
        items.value = [notification, ...items.value]
        presentToast(notification)
        if (
          opensCriticalModal(notification) &&
          preferences.value.criticalRequestModal &&
          !criticalQueue.value.includes(notification.id)
        ) {
          criticalQueue.value = [...criticalQueue.value, notification.id]
          void ensureRequest(notification.id)
        }
      }
      unreadCount.value = payload.unread_count
    } else if (event.type === 'read') {
      const ids = new Set(event.payload.notification_ids)
      items.value = items.value.map((item) =>
        ids.has(item.id) ? { ...item, read: true } : item,
      )
      unreadCount.value = event.payload.unread_count
    } else {
      const payload = event.payload
      items.value = items.value.map((item) =>
        item.id === payload.notification_id
          ? {
              ...item,
              request_state: payload.state,
              answered_at: payload.answered_at,
              answered_by: payload.answered_by,
            }
          : item,
      )
      const existing = requests.value[payload.request_id]
      if (existing !== undefined) {
        requests.value = {
          ...requests.value,
          [payload.request_id]: {
            ...existing,
            state: payload.state,
            action_id: payload.action_id,
            answered_at: payload.answered_at,
            answered_by: payload.answered_by,
            resolved_at: payload.resolved_at,
          },
        }
      }
      criticalQueue.value = criticalQueue.value.filter((id) => id !== payload.notification_id)
      unreadCount.value = payload.unread_count
      void refreshCounters()
    }
  }

  function setConnection(state: NotificationConnection): void {
    connection.value = state
  }

  // ----------------------------------------------------------- requests ---

  async function ensureRequest(notificationId: string): Promise<void> {
    if (requests.value[notificationId] !== undefined) return
    try {
      const request = await client.getActionRequest(notificationId)
      requests.value = { ...requests.value, [notificationId]: request }
      // The list projection carries no actions: the detail does (13 §4).
      const actions = request.notification?.actions ?? []
      if (actions.length > 0) {
        items.value = items.value.map((item) =>
          item.id === notificationId ? { ...item, actions } : item,
        )
      }
    } catch {
      // Detail unavailable: the card still shows what the notification has.
    }
  }

  /** Load the lifecycle detail of the interactive entries of the current page. */
  async function hydrateRequestDetails(): Promise<void> {
    const interactive = items.value
      .filter((item) => item.category === 'interactive' && requests.value[item.id] === undefined)
      .slice(0, 50)
    for (const item of interactive) {
      await ensureRequest(item.id)
    }
  }

  /** CUI-1309: one valid answer; a second click is ignored locally too. */
  async function respond(
    requestId: string,
    actionId: string,
    decision: 'accepted' | 'rejected' = 'accepted',
  ): Promise<boolean> {
    const existing = requests.value[requestId]
    if (responding.value[requestId] === true) return false
    if (existing !== undefined && existing.state !== 'pending') return false
    const notification = items.value.find((item) => item.id === requestId)
    if (notification !== undefined && notification.request_state !== 'pending') return false
    responding.value = { ...responding.value, [requestId]: true }
    responseError.value = null
    try {
      const response = await client.respondActionRequest(requestId, actionId, decision)
      requests.value = { ...requests.value, [requestId]: response.request }
      items.value = items.value.map((item) =>
        item.id === requestId ? { ...item, request_state: response.request.state } : item,
      )
      criticalQueue.value = criticalQueue.value.filter((id) => id !== requestId)
      if (response.changed) {
        toasts.show({
          level: 'success',
          title: translate('notifications.request.sent.title'),
          message: translate('notifications.request.sent.message', {
            source: response.request.source,
          }),
        })
      }
      void refreshCounters()
      return response.changed
    } catch (error) {
      responseError.value = errorMessage(error)
      return false
    } finally {
      responding.value = { ...responding.value, [requestId]: false }
    }
  }

  function decideLater(): void {
    const notification = currentCritical.value
    if (notification !== null) {
      // Explicit deferral: the request stays `pending` in the centre (13 §4.2).
      criticalQueue.value = criticalQueue.value.filter((id) => id !== notification.id)
    }
  }

  // ------------------------------------------------------------- target ---

  function knownPlugin(pluginId: string): boolean {
    if (navigation.views.some((view) => view.pluginId === pluginId)) return true
    return Object.prototype.hasOwnProperty.call(navigation.pluginStates, pluginId)
  }

  /** 13 §8.1 target resolution against the Core-provided registry. */
  function resolveNotificationTarget(notification: AppNotification): TargetResolution | null {
    return resolveTarget(
      targetReference(notification.context),
      navigation.views,
      (pluginId) => navigation.pluginState(pluginId),
      (permission) => viewPermissions.isPermissionSatisfied(permission),
      knownPlugin,
    )
  }

  /** Resolve a request target Core-side first (`get_action_request`). */
  async function resolveRequestTarget(notificationId: string): Promise<TargetResolution | null> {
    await ensureRequest(notificationId)
    const request = requests.value[notificationId]
    if (request?.target) {
      const reference = {
        plugin_id: request.target.plugin_id,
        view_id: request.target.view_id,
        params: request.target.params as Record<string, string | number | boolean>,
      }
      return resolveTarget(
        reference,
        navigation.views,
        (pluginId) => navigation.pluginState(pluginId),
        (permission) => viewPermissions.isPermissionSatisfied(permission),
        knownPlugin,
      )
    }
    const notification = items.value.find((item) => item.id === notificationId)
    return notification === undefined ? null : resolveNotificationTarget(notification)
  }

  // -------------------------------------------------------------- export ---

  /** CUI-1316: the complete request history as CSV (DATA-009 in batches). */
  async function exportRequests(): Promise<string> {
    exporting.value = true
    const collected: ActionRequest[] = []
    try {
      // The admin endpoint has no cursor: one bounded page per state covers
      // the documented 200-item cap and keeps the export honest about what
      // was fetched (the states partition the history).
      for (const state of ['', 'accepted', 'rejected', 'expired', 'cancelled']) {
        const response = await client.listActionRequests({
          limit: 200,
          ...(state ? { state } : {}),
        })
        collected.push(...response.items)
      }
      return requestsToCsv(collected)
    } finally {
      exporting.value = false
    }
  }

  /** Expiration countdown of one request (CUI-1313), refreshed by the caller. */
  function countdown(notification: AppNotification, now = Date.now()): number | null {
    const request = requests.value[notification.id]
    return secondsUntil(request?.expires_at ?? notification.expires_at ?? null, now)
  }

  function priorityLabel(priority: NotificationPriority | string): string {
    return String(priority)
  }

  return {
    items,
    nextCursor,
    unreadCount,
    pendingCriticalRequests,
    loading,
    loadingMore,
    loadError,
    connection,
    panelOpen,
    unreadOnly,
    filters,
    preferences,
    dismissed,
    requests,
    criticalQueue,
    responding,
    responseError,
    exporting,
    panelItems,
    pageItems,
    groupedPanel,
    groupedPage,
    hasUnread,
    badgeCount,
    hasCriticalRequest,
    isEmpty,
    partial,
    currentCritical,
    currentCriticalRequest,
    sources,
    load,
    refreshCounters,
    loadRequests,
    hydrateRequestDetails,
    openPanel,
    closePanel,
    setUnreadOnly,
    setFilters,
    markRead,
    markAllRead,
    clearConsultation,
    applyEvent,
    setConnection,
    ensureRequest,
    respond,
    decideLater,
    resolveNotificationTarget,
    resolveRequestTarget,
    exportRequests,
    countdown,
    priorityLabel,
    sourceEnabled,
    presentToast,
    refreshPreferences,
    ingestBridgeNotification,
  }
})
