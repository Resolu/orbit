import { translate, type TranslationKey } from '@/i18n'
import type { IconName } from '@/icons/registry'

import { FUNCTIONAL_STATES, type FunctionalState } from './types'

/** COLOR-STATE-002: every state owns a mandatory glyph, never colour alone. */
export const STATE_GLYPHS: Record<FunctionalState, IconName> = {
  idle: 'stateIdle',
  pending: 'statePending',
  running: 'stateRunning',
  paused: 'statePaused',
  completed: 'stateCompleted',
  failed: 'stateFailed',
  cancelled: 'stateCancelled',
  offline: 'stateOffline',
  unknown: 'stateUnknown',
}

const STATE_LABEL_KEYS: Record<FunctionalState, TranslationKey> = {
  idle: 'ds.status.idle',
  pending: 'ds.status.pending',
  running: 'ds.status.running',
  paused: 'ds.status.paused',
  completed: 'ds.status.completed',
  failed: 'ds.status.failed',
  cancelled: 'ds.status.cancelled',
  offline: 'ds.status.offline',
  unknown: 'ds.status.unknown',
}

/** Localised label for a canonical functional state. */
export function stateLabel(state: FunctionalState): string {
  return translate(STATE_LABEL_KEYS[state])
}

/** Accessible name "<object>: <state>" (STATUS-002 / A11Y-009). */
export function stateAccessibleLabel(state: FunctionalState, object?: string): string {
  const label = stateLabel(state)
  return object ? translate('ds.status.label', { object, state: label }) : label
}

/** Runtime guard used by data-driven descriptors (never invent a tenth state). */
export function isFunctionalState(value: string): value is FunctionalState {
  return (FUNCTIONAL_STATES as readonly string[]).includes(value)
}

/** CSS custom property for the dot colour of a state (COLOR-STATE-001). */
export function stateDotVar(state: FunctionalState): string {
  return `var(--orbit-color-state-${state}-dot)`
}

/** CSS custom property for the text colour of a state. */
export function stateTextVar(state: FunctionalState): string {
  return `var(--orbit-color-state-${state}-text)`
}
