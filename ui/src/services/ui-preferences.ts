/**
 * UI preferences of the settings page (prompt 04-11, ui 14 §2, CUI-1401).
 *
 * Core configuration lives in `config/orbit.toml` and is written through the
 * Core API; the UI preferences below are deliberately separate (prompt 04-11
 * §6): they use the same namespaced `LocalPreferenceStore` as the rest of the
 * shell (LAYOUT-014) and never travel to the Core. In v1 they are local to
 * the browser — acceptable for a single-user local application.
 */

import { LocalPreferenceStore, type PreferenceStore } from '@/services/preferences'
import type { Density } from '@/types/shell'

export type UiLanguage = 'en'
export type ToastMinLevel = 'info' | 'warning' | 'error' | 'critical'

/** Per-level toast switches of Paramètres > Notifications (13 §6). */
export interface ToastLevelPreferences {
  info: boolean
  success: boolean
  warning: boolean
  error: boolean
}

export interface UiPreferences {
  language: UiLanguage
  density: Density
  toastsEnabled: boolean
  /** Duration of non-critical toasts (1–10 s, TOAST-002). */
  toastDurationSeconds: number
  toastMinLevel: ToastMinLevel
  /** 09-03: toasts per level (the centre still receives everything). */
  toastLevels: ToastLevelPreferences
  /** 09-03: sources whose notifications are disabled (counter in settings). */
  notificationDisabledSources: string[]
  /** 09-03: optional sound, off by default (13 §6). */
  notificationSound: boolean
  /** 09-03: the critical request modal (CUI-1314 never silently disables). */
  criticalRequestModal: boolean
  /** 09-03: display preferences (NOTIF-003). */
  notificationsGroupByDay: boolean
  notificationsRelativeTime: boolean
  logsFollow: boolean
  virtualization: boolean
}

/** Preference keys (density keeps its historical 04-03 key). */
export const UI_PREFERENCE_KEYS = {
  language: 'settings.language',
  density: 'density',
  toastsEnabled: 'settings.toasts.enabled',
  toastDurationSeconds: 'settings.toasts.duration-seconds',
  toastMinLevel: 'settings.toasts.min-level',
  toastLevels: 'settings.notifications.toast-levels',
  notificationDisabledSources: 'settings.notifications.disabled-sources',
  notificationSound: 'settings.notifications.sound',
  criticalRequestModal: 'settings.notifications.critical-modal',
  notificationsGroupByDay: 'settings.notifications.group-by-day',
  notificationsRelativeTime: 'settings.notifications.relative-time',
  logsFollow: 'settings.logs.follow',
  virtualization: 'settings.virtualization',
} as const

export const TOAST_LEVEL_DEFAULTS: ToastLevelPreferences = {
  info: true,
  success: true,
  warning: true,
  error: true,
}

export const UI_PREFERENCE_DEFAULTS: UiPreferences = {
  language: 'en',
  density: 'default',
  toastsEnabled: true,
  toastDurationSeconds: 5,
  toastMinLevel: 'info',
  toastLevels: TOAST_LEVEL_DEFAULTS,
  notificationDisabledSources: [],
  notificationSound: false,
  criticalRequestModal: true,
  notificationsGroupByDay: true,
  notificationsRelativeTime: true,
  logsFollow: true,
  virtualization: true,
}

const LANGUAGES: readonly UiLanguage[] = ['en']
const TOAST_LEVELS: readonly ToastMinLevel[] = ['info', 'warning', 'error', 'critical']
const DENSITIES: readonly Density[] = ['compact', 'default', 'comfortable']

function clampDuration(value: unknown): number {
  const parsed = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(parsed)) return UI_PREFERENCE_DEFAULTS.toastDurationSeconds
  return Math.min(10, Math.max(1, Math.round(parsed)))
}

/** Read every preference with defensive fallbacks (corrupted storage). */
export function readUiPreferences(store: PreferenceStore = new LocalPreferenceStore()): UiPreferences {
  const language = store.read<UiLanguage>(
    UI_PREFERENCE_KEYS.language,
    UI_PREFERENCE_DEFAULTS.language,
  )
  const density = store.read<Density>(UI_PREFERENCE_KEYS.density, UI_PREFERENCE_DEFAULTS.density)
  const minLevel = store.read<ToastMinLevel>(
    UI_PREFERENCE_KEYS.toastMinLevel,
    UI_PREFERENCE_DEFAULTS.toastMinLevel,
  )
  const toastLevels = store.read<ToastLevelPreferences>(
    UI_PREFERENCE_KEYS.toastLevels,
    UI_PREFERENCE_DEFAULTS.toastLevels,
  )
  const disabledSources = store.read<string[]>(
    UI_PREFERENCE_KEYS.notificationDisabledSources,
    UI_PREFERENCE_DEFAULTS.notificationDisabledSources,
  )
  return {
    language: LANGUAGES.includes(language) ? language : UI_PREFERENCE_DEFAULTS.language,
    density: DENSITIES.includes(density) ? density : UI_PREFERENCE_DEFAULTS.density,
    toastsEnabled: store.read<boolean>(
      UI_PREFERENCE_KEYS.toastsEnabled,
      UI_PREFERENCE_DEFAULTS.toastsEnabled,
    ),
    toastDurationSeconds: clampDuration(
      store.read<number>(
        UI_PREFERENCE_KEYS.toastDurationSeconds,
        UI_PREFERENCE_DEFAULTS.toastDurationSeconds,
      ),
    ),
    toastMinLevel: TOAST_LEVELS.includes(minLevel) ? minLevel : UI_PREFERENCE_DEFAULTS.toastMinLevel,
    toastLevels: {
      info: toastLevels?.info ?? true,
      success: toastLevels?.success ?? true,
      warning: toastLevels?.warning ?? true,
      error: toastLevels?.error ?? true,
    },
    notificationDisabledSources: Array.isArray(disabledSources)
      ? disabledSources.filter((entry): entry is string => typeof entry === 'string')
      : [],
    notificationSound: store.read<boolean>(
      UI_PREFERENCE_KEYS.notificationSound,
      UI_PREFERENCE_DEFAULTS.notificationSound,
    ),
    criticalRequestModal: store.read<boolean>(
      UI_PREFERENCE_KEYS.criticalRequestModal,
      UI_PREFERENCE_DEFAULTS.criticalRequestModal,
    ),
    notificationsGroupByDay: store.read<boolean>(
      UI_PREFERENCE_KEYS.notificationsGroupByDay,
      UI_PREFERENCE_DEFAULTS.notificationsGroupByDay,
    ),
    notificationsRelativeTime: store.read<boolean>(
      UI_PREFERENCE_KEYS.notificationsRelativeTime,
      UI_PREFERENCE_DEFAULTS.notificationsRelativeTime,
    ),
    logsFollow: store.read<boolean>(
      UI_PREFERENCE_KEYS.logsFollow,
      UI_PREFERENCE_DEFAULTS.logsFollow,
    ),
    virtualization: store.read<boolean>(
      UI_PREFERENCE_KEYS.virtualization,
      UI_PREFERENCE_DEFAULTS.virtualization,
    ),
  }
}

/** Persist every UI preference (all-or-nothing, same browser store). */
export function writeUiPreferences(
  preferences: UiPreferences,
  store: PreferenceStore = new LocalPreferenceStore(),
): void {
  store.write(UI_PREFERENCE_KEYS.language, preferences.language)
  store.write(UI_PREFERENCE_KEYS.density, preferences.density)
  store.write(UI_PREFERENCE_KEYS.toastsEnabled, preferences.toastsEnabled)
  store.write(UI_PREFERENCE_KEYS.toastDurationSeconds, clampDuration(preferences.toastDurationSeconds))
  store.write(UI_PREFERENCE_KEYS.toastMinLevel, preferences.toastMinLevel)
  store.write(UI_PREFERENCE_KEYS.toastLevels, preferences.toastLevels)
  store.write(UI_PREFERENCE_KEYS.notificationDisabledSources, preferences.notificationDisabledSources)
  store.write(UI_PREFERENCE_KEYS.notificationSound, preferences.notificationSound)
  store.write(UI_PREFERENCE_KEYS.criticalRequestModal, preferences.criticalRequestModal)
  store.write(UI_PREFERENCE_KEYS.notificationsGroupByDay, preferences.notificationsGroupByDay)
  store.write(UI_PREFERENCE_KEYS.notificationsRelativeTime, preferences.notificationsRelativeTime)
  store.write(UI_PREFERENCE_KEYS.logsFollow, preferences.logsFollow)
  store.write(UI_PREFERENCE_KEYS.virtualization, preferences.virtualization)
}

/** Ranking used by the toast store to honour the minimum level. */
export function toastLevelRank(level: string): number {
  if (level === 'success') return 1
  if (level === 'info') return 1
  if (level === 'warning') return 2
  if (level === 'error') return 3
  if (level === 'critical') return 4
  return 1
}

export function toastMinLevelRank(level: ToastMinLevel): number {
  return toastLevelRank(level)
}
