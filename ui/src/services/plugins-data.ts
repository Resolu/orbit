/**
 * Plugins-list projection service (prompt 04-06, CUI-501..503).
 *
 * Pure transforms between the 04-04 contract (`PluginListResponse`, WS
 * envelopes) and the row model of the `/plugins` table. No business logic
 * lives here beyond presentation mapping (ARCH-001): the state semantics
 * come from `plugin-states.ts`, the data comes from the Core.
 */

import type { PluginListResponse, PluginState, UiEventEnvelope } from '@/types/core-api'

/** One sortable/filterable row of the `/plugins` table. */
export interface PluginRowModel {
  /** Registry id — also the `rowKey` of the table. */
  id: string
  /** Display name; falls back to the id (NAME-002 spirit). */
  label: string
  name: string | null
  version: string | null
  state: PluginState
  cause: string | null
  mode: string
  /** Description comes from the detail's manifest; empty in the list. */
  description: string
  installedAt: string | null
  stateChangedAt: string | null
}

/** Active filters of the list (persisted per view, LAYOUT-014). */
export interface PluginListFilters {
  search: string
  state: string
  mode: string
}

export const DEFAULT_PLUGIN_FILTERS: PluginListFilters = {
  search: '',
  state: 'all',
  mode: 'all',
}

/** List response → table rows (name falls back to the id). */
export function rowsFromListResponse(response: PluginListResponse): PluginRowModel[] {
  return response.items.map((item) => ({
    id: item.plugin_id,
    label: item.name && item.name !== '' ? item.name : item.plugin_id,
    name: item.name,
    version: item.version,
    state: item.state,
    cause: item.cause,
    mode: item.execution_mode,
    description: '',
    installedAt: item.installed_at,
    stateChangedAt: item.state_changed_at,
  }))
}

function matchesSearch(row: PluginRowModel, term: string): boolean {
  const needle = term.trim().toLowerCase()
  if (needle === '') return true
  return row.label.toLowerCase().includes(needle) || row.id.toLowerCase().includes(needle)
}

/**
 * Search (debounced by `DsSearchInput`), state and mode filters, then a
 * stable case-insensitive sort by display name (CUI-503: readable order).
 */
export function applyFilters(rows: PluginRowModel[], filters: PluginListFilters): PluginRowModel[] {
  return rows
    .filter(
      (row) =>
        matchesSearch(row, filters.search) &&
        (filters.state === 'all' || row.state === filters.state) &&
        (filters.mode === 'all' || row.mode === filters.mode),
    )
    .sort(
      (left, right) =>
        left.label.localeCompare(right.label, undefined, { sensitivity: 'base' }) ||
        left.id.localeCompare(right.id),
    )
}

/** Distinct execution modes present in the data (filter options). */
export function modesFromRows(rows: PluginRowModel[]): string[] {
  return [...new Set(rows.map((row) => row.mode))].sort()
}

/** Distinct states present in the data (filter options, CUI-501 labels). */
export function statesFromRows(rows: PluginRowModel[]): PluginState[] {
  return PLUGIN_STATE_ORDER.filter((state) => rows.some((row) => row.state === state))
}

/** Canonical display order of the architecture states (arch. 06 §1). */
export const PLUGIN_STATE_ORDER: readonly PluginState[] = [
  'active',
  'degraded',
  'starting',
  'pausing',
  'resuming',
  'stopping',
  'loading',
  'unloading',
  'paused',
  'installed',
  'installed_invalid',
  'failed',
  'disabled',
  'uninstalled_data',
  'absent',
]

/** Targeted `state.changed` update (CUI-207): one row, never a refetch. */
export function applyStateChange(
  rows: PluginRowModel[],
  pluginId: string,
  newState: PluginState,
): PluginRowModel[] {
  return rows.map((row) => (row.id === pluginId ? { ...row, state: newState } : row))
}

/** Uninstall signal (CUI-208): the row leaves the list, never a plain hole. */
export function removeRow(rows: PluginRowModel[], pluginId: string): PluginRowModel[] {
  return rows.filter((row) => row.id !== pluginId)
}

/** Human-readable data-space size (CUI-509: sizes only, never content). */
export function formatDataSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB'] as const
  const exponent = Math.min(units.length - 1, Math.floor(Math.log10(bytes) / 3))
  const value = bytes / 1000 ** exponent
  const digits = value >= 100 || exponent === 0 ? 0 : 1
  return `${value.toFixed(digits)} ${units[exponent]}`
}

/**
 * True when the envelope announces that a plugin disappeared from the
 * registry: an explicit uninstall lifecycle event or a transition to
 * `absent`. The UI then removes the row **and** raises a toast (CUI-208).
 */
export function isUninstallSignal(envelope: UiEventEnvelope): string | null {
  const type = envelope.type
  if (type.endsWith('.uninstalled')) {
    const id = envelope.payload['plugin_id']
    return typeof id === 'string' ? id : null
  }
  if (type.endsWith('.state.changed') && envelope.payload['new_state'] === 'absent') {
    const id = envelope.payload['plugin_id']
    return typeof id === 'string' ? id : null
  }
  return null
}
