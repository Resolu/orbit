/**
 * Capabilities domain helpers (prompt 04-09, ui 07).
 *
 * Pure projection helpers: no authorization decision, no mutation (ARCH-004,
 * CUI-104/CUI-701). They only shape Core projections for the /capabilities UI.
 */
import type { CapabilityCatalogItem, CapabilityConsumer } from '@/types/core-api'

export type AuthorizationFilter = 'all' | 'authorized' | 'not_authorized' | 'pending'

export interface CapabilityFilters {
  query: string
  kind: string
  provider: string
  authorization: AuthorizationFilter
}

export const EMPTY_CAPABILITY_FILTERS: CapabilityFilters = {
  query: '',
  kind: '',
  provider: '',
  authorization: 'all',
}

export function matchesCapabilityFilters(
  item: CapabilityCatalogItem,
  filters: CapabilityFilters,
): boolean {
  const term = filters.query.trim().toLowerCase()
  if (term && !item.ref.toLowerCase().includes(term) && !item.description.toLowerCase().includes(term)) {
    return false
  }
  if (filters.kind && item.kind !== filters.kind) return false
  if (filters.provider && item.provider.plugin_id !== filters.provider) return false
  if (filters.authorization === 'authorized' && item.access.grants_active < 1) return false
  if (
    filters.authorization === 'not_authorized' &&
    (item.access.grants_active > 0 || item.access.requests_pending > 0)
  ) {
    return false
  }
  if (filters.authorization === 'pending' && item.access.requests_pending < 1) return false
  return true
}

export function hasActiveFilters(filters: CapabilityFilters): boolean {
  return (
    filters.query.trim() !== '' ||
    filters.kind !== '' ||
    filters.provider !== '' ||
    filters.authorization !== 'all'
  )
}

export function availabilityUiState(item: CapabilityCatalogItem): 'running' | 'offline' | 'cancelled' {
  if (item.availability.status === 'available') return 'running'
  if (item.availability.status === 'withdrawn') return 'cancelled'
  return 'offline'
}

export function consumerUiState(
  state: CapabilityConsumer['state'],
): 'running' | 'cancelled' | 'pending' {
  if (state === 'granted') return 'running'
  if (state === 'request_pending') return 'pending'
  return 'cancelled'
}

export function countPending(items: readonly CapabilityCatalogItem[]): number {
  return items.reduce((sum, item) => sum + (item.access.requests_pending > 0 ? 1 : 0), 0)
}

export function pendingRequestTotal(items: readonly CapabilityCatalogItem[]): number {
  return items.reduce((sum, item) => sum + item.access.requests_pending, 0)
}
