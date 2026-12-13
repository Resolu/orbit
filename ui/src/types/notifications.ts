/**
 * Notifications UI types (prompt 09-03, ui 13).
 *
 * Mirrors the administration projections of 09-01/09-02
 * (`core/src/orbit/core/api/models.py`). The UI never invents a business
 * rule here: `priority`, `category`, `level` and `request_state` are Core
 * values rendered as-is (CUI-1306).
 */

export type NotificationPriority = 'low' | 'normal' | 'critical'
export type NotificationLevel = 'info' | 'success' | 'warning' | 'error'
export type NotificationCategory = 'informative' | 'interactive'
export type RequestState = 'pending' | 'accepted' | 'rejected' | 'expired' | 'cancelled'
export type ActionStyle = 'primary' | 'danger' | 'neutral'

/** One action declared by the emitter (CUI-1308: the Core never runs it). */
export interface NotificationAction {
  id: string
  label: string
  style: ActionStyle | string
}

/** One persisted notification (ui 13 §1). `title`/`body` are plain text. */
export interface AppNotification {
  id: string
  source: string
  category: NotificationCategory | string
  level: NotificationLevel | string
  priority: NotificationPriority | string
  title: string
  body: string
  actions: NotificationAction[]
  request_state: RequestState | string | null
  context: Record<string, unknown>
  read: boolean
  created_at: string
  read_at: string | null
  answered_at: string | null
  answered_by: string | null
  expires_at: string | null
  channels: string[]
  aggregation_key: string | null
  aggregation_count: number
  aggregation_started_at: string | null
}

/** `GET /api/core/notifications` answer (CUI-1305 + live counters). */
export interface NotificationListResponse {
  items: AppNotification[]
  next_cursor: string | null
  unread_count: number
  pending_critical_requests: number
}

/** `GET /api/core/notifications/counters`. */
export interface NotificationCounters {
  unread_count: number
  pending_critical_requests: number
}

/** `POST /api/core/notifications/{id}/read` answer. */
export interface NotificationReadResponse {
  notification: AppNotification
  unread_count: number
}

/** `POST /api/core/notifications/read-all` answer. */
export interface NotificationBulkReadResponse {
  marked: string[]
  unread_count: number
}

/** One action request lifecycle projection (09-02). */
export interface ActionRequest {
  request_id: string
  source: string
  state: RequestState | string
  action_id: string | null
  context: Record<string, unknown>
  target_valid: boolean
  target_error: string | null
  created_at: string
  expires_at: string | null
  answered_at: string | null
  answered_by: string | null
  resolved_at: string | null
  relay_state: string
  relayed_at: string | null
  notification: AppNotification | null
  target: ResolvedTarget | null
}

/** Target resolved Core-side (CUI-1317): a bounded internal reference. */
export interface ResolvedTarget {
  plugin_id: string
  view_id: string
  route: string
  params: Record<string, unknown>
}

export interface ActionRequestListResponse {
  items: ActionRequest[]
}

export interface ActionRequestResponse {
  request: ActionRequest
  changed: boolean
  relayed: boolean
}

/** Typed payloads of the `/api/core/events` notification family. */
export interface NotificationCreatedPayload {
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
  unread_count: number
}

export interface NotificationReadPayload {
  notification_ids: string[]
  unread_count: number
}

export interface NotificationRequestResolvedPayload {
  request_id: string
  notification_id: string
  source: string
  state: string
  action_id: string | null
  answered_at: string | null
  answered_by: string | null
  resolved_at: string
  unread_count: number
}

/** Server-side filters of the history page (CUI-1305). */
export interface NotificationFilters {
  category: string
  level: string
  priority: string
  source: string
  requestState: string
  query: string
}
