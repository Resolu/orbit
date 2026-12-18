/** Health endpoint client: strict parsing, never throws on bad data (CUI-202). */
import { coreApiBase } from '@/services/api-base'
import { effectiveToken, markAuthRejected } from '@/services/auth-token'
import {
  CORE_HEALTH_STATUSES,
  INITIAL_HEALTH,
  type ComponentHealth,
  type HealthSnapshot,
  type HealthStatus,
  type PluginHealthAggregate,
} from '@/types/shell'

/** Absolute health URL of the configured Core (web same-origin or desktop loopback). */
export function healthEndpoint(): string {
  return `${coreApiBase()}/health`
}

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
    pluginHealth: parsePluginHealth(raw['health']),
  }
}

/** HealthMonitor aggregate of the extended report (CUI-202), tolerant shape. */
function parsePluginHealth(raw: unknown): PluginHealthAggregate | null {
  if (!isRecord(raw)) return null
  const degraded = raw['degraded']
  const failed = raw['failed']
  const tracked = raw['plugins_tracked']
  if (
    typeof degraded !== 'number' ||
    typeof failed !== 'number' ||
    typeof tracked !== 'number'
  ) {
    return null
  }
  return { degraded, failed, tracked }
}

/** Fetch the Core health; a network failure yields the `offline` state (ERR-004). */
export async function fetchHealth(impl: typeof fetch = globalThis.fetch): Promise<HealthSnapshot> {
  let response: Response
  const headers: Record<string, string> = { Accept: 'application/json' }
  // The health route is authenticated like every admin route (API-AUTH-001):
  // the pasted UI token wins over the desktop injection, and the dev proxy
  // remains a fallback when neither exists (OQ-05).
  const token = effectiveToken()
  if (token !== null && token !== '') headers.Authorization = `Bearer ${token}`
  try {
    response = await impl(healthEndpoint(), { headers })
  } catch {
    return { ...INITIAL_HEALTH, status: 'offline', reason: 'network' }
  }
  if (!response.ok) {
    // Surface the authentication problem instead of a generic empty state.
    if (response.status === 401) markAuthRejected()
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
  try {
    return parseHealthReport(await response.json())
  } catch {
    // Malformed payload is invalid data, not a lost connection (CUI-202).
    return { ...INITIAL_HEALTH, reason: 'invalid' }
  }
}
