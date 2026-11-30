/** Health endpoint client: strict parsing, never throws on bad data (CUI-202). */
import {
  CORE_HEALTH_STATUSES,
  INITIAL_HEALTH,
  type ComponentHealth,
  type HealthSnapshot,
  type HealthStatus,
} from '@/types/shell'

export const HEALTH_ENDPOINT = '/api/core/health'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Validate an /api/core/health payload; malformed data yields `unknown`, never a crash. */
export function parseHealthReport(raw: unknown): HealthSnapshot {
  if (!isRecord(raw)) {
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
  const status = raw['status']
  const components = raw['components']
  if (
    typeof status !== 'string' ||
    !CORE_HEALTH_STATUSES.includes(status as (typeof CORE_HEALTH_STATUSES)[number]) ||
    !Array.isArray(components) ||
    !components.every(
      (item) =>
        isRecord(item) && typeof item['name'] === 'string' && typeof item['state'] === 'string',
    )
  ) {
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
  return {
    status: status as HealthStatus,
    components: components.map((item): ComponentHealth => ({
      name: String(item['name']),
      state: String(item['state']),
    })),
    observedAt: Date.now(),
    reason: null,
  }
}

/** Fetch the Core health; a network failure yields the `offline` state (ERR-004). */
export async function fetchHealth(impl: typeof fetch = globalThis.fetch): Promise<HealthSnapshot> {
  let response: Response
  try {
    response = await impl(HEALTH_ENDPOINT, { headers: { Accept: 'application/json' } })
  } catch {
    return { ...INITIAL_HEALTH, status: 'offline', reason: 'network' }
  }
  if (!response.ok) {
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
  try {
    return parseHealthReport(await response.json())
  } catch {
    // Malformed payload is invalid data, not a lost connection (CUI-202).
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
}
