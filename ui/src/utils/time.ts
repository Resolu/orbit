import { translate } from '@/i18n'

/** TIME-002: relative, human-readable timestamps; the caller exposes the absolute one in a tooltip. */
export function formatRelativeTime(iso: string, now: number = Date.now()): string {
  const timestamp = Date.parse(iso)
  if (Number.isNaN(timestamp)) return iso
  const deltaSeconds = Math.round((timestamp - now) / 1000)
  const past = deltaSeconds < 0
  const value = Math.abs(deltaSeconds)

  const unit = (): { count: number; key: Parameters<typeof translate>[0] } => {
    if (value < 10) return { count: value, key: past ? 'ds.time.justNow' : 'ds.time.inSeconds' }
    if (value < 60) {
      return { count: value, key: past ? 'ds.time.secondsAgo' : 'ds.time.inSeconds' }
    }
    if (value < 3600) {
      return {
        count: Math.floor(value / 60),
        key: past ? 'ds.time.minutesAgo' : 'ds.time.inMinutes',
      }
    }
    if (value < 86_400) {
      return { count: Math.floor(value / 3600), key: past ? 'ds.time.hoursAgo' : 'ds.time.inHours' }
    }
    return { count: Math.floor(value / 86_400), key: past ? 'ds.time.daysAgo' : 'ds.time.inDays' }
  }

  const { count, key } = unit()
  if (key === 'ds.time.justNow') return translate(key)
  return translate(key, { count })
}

/** TIME-001: technical absolute timestamp (ISO 8601, UTC). */
export function formatAbsoluteTime(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toISOString()
}

/** TIME-003: absolute readable timestamp with the user's time zone name. */
export function formatAbsoluteTooltip(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return `${date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })} (${timeZone})`
}
