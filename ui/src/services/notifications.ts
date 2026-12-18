/**
 * Notification presentation helpers (prompt 09-03, ui 13).
 *
 * Pure functions only: the UI renders what the Core decided. In particular
 * `priority` drives the available channels (CUI-1306) and the target is a
 * bounded internal reference (CUI-1317), never a free URL.
 */

import type { TranslationKey } from '@/i18n'
import type { PluginView } from '@/types/navigation'
import type {
  ActionRequest,
  AppNotification,
  NotificationPriority,
  RequestState,
} from '@/types/notifications'

/** Verified origin label (CUI-1301): "Orbit Core" or the plugin name. */
export function sourceLabel(source: string, pluginName?: string): string {
  if (source === 'core') return 'Orbit Core'
  const pluginId = source.startsWith('plugin:') ? source.slice('plugin:'.length) : source
  return pluginName && pluginName.length > 0 ? pluginName : pluginId
}

/** Plugin id of a source, or `null` for the Core (CUI-1301). */
export function sourcePluginId(source: string): string | null {
  if (source === 'core') return null
  return source.startsWith('plugin:') ? source.slice('plugin:'.length) : source
}

/** CUI-1306: only `normal` and `critical` reach the toast channel. */
export function producesToast(priority: NotificationPriority | string): boolean {
  return priority === 'normal' || priority === 'critical'
}

/** CUI-1306: only a `critical` interactive request opens the dedicated modal. */
export function opensCriticalModal(notification: AppNotification): boolean {
  return (
    notification.priority === 'critical' &&
    notification.category === 'interactive' &&
    notification.request_state === 'pending'
  )
}

/** CUI-1313: seconds left before `expires_at` (negative once past). */
export function secondsUntil(expiresAt: string | null, now: number = Date.now()): number | null {
  if (expiresAt === null) return null
  const deadline = Date.parse(expiresAt)
  if (Number.isNaN(deadline)) return null
  return Math.round((deadline - now) / 1000)
}

/** `mm:ss` mono countdown shown under one minute (CUI-1313). */
export function formatCountdown(seconds: number): string {
  const clamped = Math.max(0, seconds)
  const minutes = Math.floor(clamped / 60)
  const rest = clamped % 60
  return `${minutes}:${String(rest).padStart(2, '0')}`
}

/** Final-state label of a request card (CUI-1309). */
export function requestStateLabel(state: RequestState | string): TranslationKey {
  switch (state) {
    case 'accepted':
      return 'notifications.request.state.accepted'
    case 'rejected':
      return 'notifications.request.state.rejected'
    case 'expired':
      return 'notifications.request.state.expired'
    case 'cancelled':
      return 'notifications.request.state.cancelled'
    default:
      return 'notifications.request.state.pending'
  }
}

/** CUI-1302: technical content is only what the emitter put in the context. */
export function technicalContent(notification: AppNotification): string | null {
  const context = notification.context
  for (const key of ['command', 'code', 'technical']) {
    const value = context[key]
    if (typeof value === 'string' && value.trim().length > 0) return value
  }
  return null
}

/** Bounded target reference of a notification context (CUI-1317/1318). */
export interface TargetReference {
  plugin_id: string
  view_id: string
  params: Record<string, string | number | boolean>
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function simpleParams(raw: unknown): Record<string, string | number | boolean> {
  const params: Record<string, string | number | boolean> = {}
  if (!isRecord(raw)) return params
  for (const [key, value] of Object.entries(raw)) {
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
      params[key] = value
    }
  }
  return params
}

/** Read `context.target`, dropping anything that is not a bounded reference. */
export function targetReference(context: Record<string, unknown>): TargetReference | null {
  const target = context['target']
  if (!isRecord(target)) return null
  const pluginId = target['plugin_id']
  const viewId = target['view_id']
  if (typeof pluginId !== 'string' || pluginId.length === 0) return null
  if (typeof viewId !== 'string' || viewId.length === 0) return null
  return { plugin_id: pluginId, view_id: viewId, params: simpleParams(target['params']) }
}

export type TargetResolution =
  | { status: 'ok'; route: string; reference: TargetReference }
  | { status: 'disabled' | 'removed' | 'missing' | 'forbidden'; reference: TargetReference }

/**
 * Resolve a bounded reference against the navigation registry (CUI-1317).
 *
 * The registry and the plugin states come from the Core (DEC-T13 snapshot);
 * an unknown reference is invalid and never followed. This is the display
 * decision of 13 §8.1, the Core still revalidates on the real navigation.
 */
export function resolveTarget(
  reference: TargetReference | null,
  views: readonly PluginView[],
  pluginState: (pluginId: string) => string,
  permissionSatisfied: (permission: string) => boolean,
  knownPlugin: (pluginId: string) => boolean = () => true,
): TargetResolution | null {
  if (reference === null) return null
  if (pluginState(reference.plugin_id) === 'disabled') {
    return { status: 'disabled', reference }
  }
  const view = views.find(
    (entry) =>
      entry.pluginId === reference.plugin_id &&
      (entry.viewId === reference.view_id ||
        entry.viewId === `${reference.plugin_id}.${reference.view_id}`),
  )
  if (view === undefined) {
    // No registered view: an unknown plugin is treated as uninstalled (no
    // trace in the registry), otherwise the page disappeared in a newer
    // version. Both are invalid targets, never followed (CUI-1317).
    return { status: knownPlugin(reference.plugin_id) ? 'missing' : 'removed', reference }
  }
  if (view.permission !== null && !permissionSatisfied(view.permission)) {
    return { status: 'forbidden', reference }
  }
  return { status: 'ok', route: view.route, reference }
}

/** Build the bounded query string of a resolved target (CUI-1318). */
export function targetQuery(params: Record<string, string | number | boolean>): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) query.set(key, String(value))
  return query.size > 0 ? `?${query.toString()}` : ''
}

/** Group notifications by calendar day, newest first (NOTIF-003). */
export interface NotificationDayGroup {
  key: string
  date: Date
  items: AppNotification[]
}

export function groupByDay(
  items: readonly AppNotification[],
  group: boolean,
  now: Date = new Date(),
): NotificationDayGroup[] {
  if (!group) {
    return items.length === 0
      ? []
      : [{ key: 'all', date: now, items: [...items] }]
  }
  const groups: NotificationDayGroup[] = []
  const byKey = new Map<string, NotificationDayGroup>()
  for (const item of items) {
    const date = new Date(item.created_at)
    const key = Number.isNaN(date.getTime())
      ? 'unknown'
      : `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`
    let group = byKey.get(key)
    if (group === undefined) {
      group = { key, date, items: [] }
      byKey.set(key, group)
      groups.push(group)
    }
    group.items.push(item)
  }
  return groups
}

/** Category glyph of a notification list entry. */
export function notificationIcon(notification: AppNotification): string {
  if (notification.category === 'interactive') return 'notifications'
  switch (notification.level) {
    case 'success':
      return 'success'
    case 'warning':
      return 'warning'
    case 'error':
      return 'error'
    default:
      return 'info'
  }
}

/** Client-side search over title/body/source (CUI-307). */
export function matchesQuery(notification: AppNotification, query: string): boolean {
  const term = query.trim().toLowerCase()
  if (term === '') return true
  return [notification.title, notification.body, notification.source]
    .join(' ')
    .toLowerCase()
    .includes(term)
}

export interface RequestExportRow {
  request_id: string
  source: string
  state: string
  action_id: string
  created_at: string
  answered_at: string
  answered_by: string
  resolved_at: string
  relay_state: string
}

/** CUI-1316: CSV of the human decision history (no markup, escaped fields). */
export function requestsToCsv(requests: readonly ActionRequest[]): string {
  const header = [
    'request_id',
    'source',
    'state',
    'action_id',
    'created_at',
    'answered_at',
    'answered_by',
    'resolved_at',
    'relay_state',
  ]
  const escape = (value: string | null): string => {
    const text = value ?? ''
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  const rows = requests.map((request) =>
    [
      request.request_id,
      request.source,
      request.state,
      request.action_id,
      request.created_at,
      request.answered_at,
      request.answered_by,
      request.resolved_at,
      request.relay_state,
    ]
      .map(escape)
      .join(','),
  )
  return [header.join(','), ...rows].join('\n')
}

/** Relative timestamp of a list entry (NOTIF-003); `now` injected for tests. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const then = Date.parse(iso)
  if (Number.isNaN(then)) return ''
  const seconds = Math.max(0, Math.round((now - then) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h`
  return `${Math.round(hours / 24)}d`
}
