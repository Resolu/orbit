/**
 * Tools domain helpers (prompt 06-03, ui 06).
 *
 * Pure projection helpers — no authorization decision, no mutation (ARCH-004,
 * CUI-104/CUI-601..603): they only shape the Core projections for the /tools
 * UI. Grants and revocations are applied and journalised Core-side
 * (PERM-002/007); the CUI-604 dangerous guard is server-side (CUI-1701).
 */
import type {
  Grant,
  ToolCatalogItem,
  ToolConsumer,
  ToolDetail,
  ToolRecommendation,
  ToolRecommendationGroup,
} from '@/types/core-api'
import type { FunctionalState } from '@/components/ds/types'

export type ToolRisk = 'safe' | 'effectful' | 'dangerous'

export interface ToolFilters {
  query: string
  provider: string
  risk: string
  status: string
}

export const EMPTY_TOOL_FILTERS: ToolFilters = {
  query: '',
  provider: '',
  risk: '',
  status: '',
}

export function matchesToolFilters(item: ToolCatalogItem, filters: ToolFilters): boolean {
  const term = filters.query.trim().toLowerCase()
  if (term && !item.ref.toLowerCase().includes(term) && !item.description.toLowerCase().includes(term)) {
    return false
  }
  if (filters.provider && item.provider.plugin_id !== filters.provider) return false
  if (filters.risk && (item.risk ?? '') !== filters.risk) return false
  if (filters.status && item.availability.status !== filters.status) return false
  return true
}

export function hasActiveToolFilters(filters: ToolFilters): boolean {
  return (
    filters.query.trim() !== '' ||
    filters.provider !== '' ||
    filters.risk !== '' ||
    filters.status !== ''
  )
}

/**
 * CUI-601: the risk is rendered through the feedback triad (COLOR-STATE-*),
 * never colour alone — the descriptive tooltip and the `triangle-alert`
 * glyph of `dangerous` live in `ToolRiskBadge`.
 */
export function riskUiState(risk: ToolRisk | null): FunctionalState {
  if (risk === 'safe') return 'completed'
  if (risk === 'effectful') return 'paused'
  if (risk === 'dangerous') return 'failed'
  return 'unknown'
}

/** Availability axis (CUI-602): a withdrawn tool renders `offline`, never active. */
export function toolAvailabilityUiState(
  item: Pick<ToolCatalogItem, 'availability'>,
): FunctionalState {
  if (item.availability.status === 'available') return 'running'
  if (item.availability.status === 'withdrawn') return 'offline'
  return 'paused'
}

/** Authorization axis of the consumer rows (CUI-603/104). */
export function consumerUiState(state: ToolConsumer['state']): FunctionalState {
  if (state === 'granted') return 'running'
  if (state === 'request_pending') return 'pending'
  return 'cancelled'
}

/** A consumer principal links to the plugin detail when it is a plugin. */
export function consumerLink(consumer: string): string | null {
  return consumer.startsWith('plugin:') && consumer !== 'plugin:'
    ? `/plugins/${encodeURIComponent(consumer.slice('plugin:'.length))}`
    : null
}

/** CUI-312 detail route of one tool (major-less route form). */
export function toolDetailPath(item: Pick<ToolCatalogItem, 'provider' | 'name'>): string {
  return `/tools/${encodeURIComponent(item.provider.plugin_id)}/${encodeURIComponent(item.name)}`
}

/** Build the major-less API reference of the CUI-312 detail route. */
export function toolRefFromRouteParams(provider: string, name: string): string | null {
  const cleanedProvider = provider.trim()
  const cleanedName = name.trim()
  if (cleanedProvider === '' || cleanedName === '') return null
  return `tool:${cleanedProvider}:${cleanedName}`
}

export interface PluginToolAccess {
  /** The consumer plugin of the reverse view (ui 06 §4). */
  pluginId: string
  pluginName: string
  state: string
  /** Tools with an active grant for this consumer (the activated ones). */
  activeTools: Grant[]
  /** Manifest suggestions without an active grant (CUI-506 — no right). */
  recommendedTools: ToolRecommendation[]
}

/**
 * Reverse per-plugin view of the « Accès par plugin » tab (ui 06 §4): the
 * same AuthorizationRegistry truth as /permissions (CUI-801), grouped by
 * consumer plugin and merged with the manifest suggestions of 06-01.
 * Suggestions already covered by an active grant are not duplicated.
 */
export function buildPluginToolAccess(
  groups: readonly ToolRecommendationGroup[],
  grants: readonly Grant[],
): PluginToolAccess[] {
  const toolGrants = grants.filter((grant) => grant.capability.startsWith('tool:'))
  const byPlugin = new Map<string, PluginToolAccess>()
  const groupConsumers = new Set<string>()

  for (const group of groups) {
    const consumer = `plugin:${group.plugin_id}`
    groupConsumers.add(consumer)
    const activeTools = toolGrants.filter(
      (grant) => grant.consumer === consumer && grant.state === 'active',
    )
    const recommendedTools = group.tools.filter(
      (suggestion) =>
        !suggestion.registered ||
        !activeTools.some((grant) => grant.capability === suggestion.ref),
    )
    byPlugin.set(group.plugin_id, {
      pluginId: group.plugin_id,
      pluginName: group.plugin_name || group.plugin_id,
      state: group.state,
      activeTools: [...activeTools].sort((a, b) => a.capability.localeCompare(b.capability)),
      recommendedTools,
    })
  }

  // Plugins that hold tool grants but declare no recommendations: they are
  // still consumer rows of the reverse view (a grant never disappears).
  for (const grant of toolGrants) {
    const pluginId = grant.consumer.startsWith('plugin:') ? grant.consumer.slice('plugin:'.length) : ''
    if (pluginId === '' || byPlugin.has(pluginId)) continue
    byPlugin.set(pluginId, {
      pluginId,
      pluginName: pluginId,
      state: 'active',
      activeTools: toolGrants
        .filter((entry) => entry.consumer === grant.consumer && entry.state === 'active')
        .sort((a, b) => a.capability.localeCompare(b.capability)),
      recommendedTools: [],
    })
  }

  return [...byPlugin.values()].sort((a, b) => a.pluginId.localeCompare(b.pluginId))
}

/** Sort key of the catalogue: provider then name (stable, readable). */
export function compareToolItems(a: ToolCatalogItem, b: ToolCatalogItem): number {
  return a.ref.localeCompare(b.ref)
}

/**
 * CUI-602 display marking: a tool whose provider signalled a withdrawal
 * (or whose row was locally marked from a `capability.withdrawn` event)
 * renders `withdrawn` until the GET reconciliation drops it — never an
 * active ghost. The availability only ever goes **down** from here; the
 * Core stays the single truth (DEC-T13).
 */
export function markWithdrawn(
  item: ToolCatalogItem,
  reason: string,
): ToolCatalogItem {
  if (item.availability.status === 'withdrawn') return item
  return {
    ...item,
    availability: {
      ...item.availability,
      status: 'withdrawn',
      label: 'Withdrawn — provider stopping',
      reason,
    },
  }
}

/** `audited` + `risk` header summary of the tool detail (ui 06 §3). */
export function auditSummary(detail: ToolDetail): string {
  return detail.audited ? 'yes' : 'no'
}
