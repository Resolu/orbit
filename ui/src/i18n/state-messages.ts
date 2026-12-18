import type { TranslationKey } from './en'
import { SHELL_STATES, type ShellState } from '@/types/shell'

/** Shell-level declaration of the eight UX-006 states (V-11). */
export const SHELL_STATE_MESSAGES: Record<ShellState, TranslationKey> = {
  loading: 'state.loading',
  empty: 'state.empty',
  error: 'state.error',
  success: 'state.success',
  disabled: 'state.disabled',
  readOnly: 'state.readOnly',
  partial: 'state.partial',
  offline: 'state.offline',
}

export function isShellState(value: string): value is ShellState {
  return (SHELL_STATES as readonly string[]).includes(value)
}
