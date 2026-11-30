/** Shell-level domain types. No business logic lives in the UI Host (ARCH-001). */

export type Density = 'compact' | 'default' | 'comfortable'
export type WidthRegime = 'compact' | 'regular' | 'wide'
export type BannerKind = 'offline' | 'startup' | null

/** Core lifecycle states served by GET /api/core/health (core/src/orbit/core/app.py). */
export const CORE_HEALTH_STATUSES = [
  'stopped',
  'starting',
  'running',
  'stopping',
  'failed',
] as const

export type HealthStatus = (typeof CORE_HEALTH_STATUSES)[number] | 'unknown' | 'offline'
export type HealthFailureReason = 'network' | 'invalid' | null

export interface ComponentHealth {
  name: string
  state: string
}

export interface HealthSnapshot {
  status: HealthStatus
  components: readonly ComponentHealth[]
  /** `null` until the first measurement is received (CUI-202). */
  observedAt: number | null
  reason: HealthFailureReason
}

export const INITIAL_HEALTH: HealthSnapshot = {
  status: 'unknown',
  components: [],
  observedAt: null,
  reason: null,
}

/** The eight interface states required by UX-006 / V-11. */
export const SHELL_STATES = [
  'loading',
  'empty',
  'error',
  'success',
  'disabled',
  'readOnly',
  'partial',
  'offline',
] as const

export type ShellState = (typeof SHELL_STATES)[number]
