/**
 * CUI-501 (VALIDATED — UI-DEC-P03) — mapping of the 13 architecture plugin
 * states (arch. 06 §1: 7 persistent + 6 transient + 2 failure) onto the 9
 * canonical UI states of the design system (`color.state.*`,
 * COLOR-STATE-001/003 — no local tenth state).
 *
 * `Degraded` does not exist in the canonical table: it renders as
 * `running` + an inline warning Alert (COLOR-STATE-003, UI 05 §1). An
 * object whose health is not yet known is `unknown` (AGENT-002).
 */

import type { FunctionalState } from '@/components/ds/types'
import type { TranslationKey } from '@/i18n'
import type { PluginState } from '@/types/core-api'

/** The 9 canonical states (closed catalogue, COLOR-STATE-001). */
export type PluginUiState = FunctionalState

/** One line of the CUI-501 mapping table (UI 05 §1). */
export interface PluginStateView {
  /** Canonical UI state (`color.state.*`). */
  uiState: PluginUiState
  /** Readable label (I18N-001: English strings, `plugins.state.*` keys). */
  labelKey: TranslationKey
  /**
   * Inline warning level of the Alert to add when `warningLevel` is set —
   * only `degraded` uses it (running + Alert warning inline, UI 05 §1).
   */
  warningLevel: 'warning' | null
  /** True while a lifecycle transition is running (CUI-502). */
  transitioning: boolean
}

/** Mapping entry per architecture state — the single source of truth. */
export const PLUGIN_STATE_VIEWS: Record<PluginState, PluginStateView> = {
  installed: {
    uiState: 'idle',
    labelKey: 'plugins.state.installed',
    warningLevel: null,
    transitioning: false,
  },
  installed_invalid: {
    uiState: 'failed',
    labelKey: 'plugins.state.invalid',
    warningLevel: null,
    transitioning: false,
  },
  disabled: {
    uiState: 'offline',
    labelKey: 'plugins.state.disabled',
    warningLevel: null,
    transitioning: false,
  },
  loading: {
    uiState: 'pending',
    labelKey: 'plugins.state.initializing',
    warningLevel: null,
    transitioning: true,
  },
  starting: {
    uiState: 'running',
    labelKey: 'plugins.state.starting',
    warningLevel: null,
    transitioning: true,
  },
  active: {
    uiState: 'running',
    labelKey: 'plugins.state.active',
    warningLevel: null,
    transitioning: false,
  },
  paused: {
    uiState: 'paused',
    labelKey: 'plugins.state.paused',
    warningLevel: null,
    transitioning: false,
  },
  pausing: {
    uiState: 'pending',
    labelKey: 'plugins.state.pausing',
    warningLevel: null,
    transitioning: true,
  },
  resuming: {
    uiState: 'pending',
    labelKey: 'plugins.state.resuming',
    warningLevel: null,
    transitioning: true,
  },
  stopping: {
    uiState: 'pending',
    labelKey: 'plugins.state.stopping',
    warningLevel: null,
    transitioning: true,
  },
  unloading: {
    uiState: 'unknown',
    labelKey: 'plugins.state.unloading',
    warningLevel: null,
    transitioning: true,
  },
  failed: {
    uiState: 'failed',
    labelKey: 'plugins.state.failed',
    warningLevel: null,
    transitioning: false,
  },
  degraded: {
    // COLOR-STATE-003: no custom state — running + warning Alert inline.
    uiState: 'running',
    labelKey: 'plugins.state.degraded',
    warningLevel: 'warning',
    transitioning: false,
  },
  uninstalled_data: {
    uiState: 'offline',
    labelKey: 'plugins.state.uninstalledData',
    warningLevel: null,
    transitioning: false,
  },
  absent: {
    uiState: 'unknown',
    labelKey: 'plugins.state.unknown',
    warningLevel: null,
    transitioning: false,
  },
}

/** View of one state (guarded runtime accessor — never invent a 10th state). */
export function pluginStateView(state: PluginState): PluginStateView {
  return PLUGIN_STATE_VIEWS[state] ?? PLUGIN_STATE_VIEWS['absent']
}

/**
 * Available lifecycle actions per state (CUI-503: an unavailable action is
 * rendered **disabled with a tooltip**, never hidden — this is what makes
 * the state model readable). Every action goes through the 04-04 admin API.
 */
export type PluginActionKind = 'activate' | 'deactivate' | 'stop' | 'resume'

/** States from which each action is legal (arch. 06 §2 state machine). */
export const ACTION_LEGAL_STATES: Record<PluginActionKind, readonly PluginState[]> = {
  activate: ['installed', 'disabled'],
  deactivate: ['active', 'paused', 'stopping', 'starting', 'loading', 'degraded'],
  stop: ['active', 'paused', 'degraded'],
  resume: ['paused'],
}

export function isActionAvailable(action: PluginActionKind, state: PluginState): boolean {
  return ACTION_LEGAL_STATES[action].includes(state)
}

/** Uninstall is offered from every folder-present durable state. */
export function canUninstall(state: PluginState): boolean {
  return (
    state !== 'uninstalled_data' &&
    state !== 'absent' &&
    !['loading', 'starting', 'stopping', 'pausing', 'resuming', 'unloading'].includes(state)
  )
}
