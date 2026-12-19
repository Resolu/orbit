import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { LocalPreferenceStore } from '@/services/preferences'
import {
  parseNavigationEvent,
  type NavigationEventSource,
  type Unsubscribe,
} from '@/services/navigation-events'
import { isPluginRouteAllowed } from '@/services/router'
import type {
  NavigationEventPayload,
  PluginGroup,
  PluginState,
  PluginView,
  SearchItem,
} from '@/types/navigation'

const SECTIONS_KEY = 'navigation.sections'

/** `github-connector` → `Github Connector` until 04-04 exposes the display name. */
export function humanizePluginId(pluginId: string): string {
  return pluginId
    .split(/[-_.]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function toPluginView(event: NavigationEventPayload): PluginView {
  return {
    viewId: event.view_id,
    pluginId: event.plugin_id,
    pluginLabel: humanizePluginId(event.plugin_id),
    label: event.label,
    icon: event.icon,
    route: event.route,
    section: event.section,
    permission: event.permission,
    title: event.title,
    description: event.description,
    shortcuts: [...event.shortcuts],
    uiVersion: event.ui_version,
    renderer: event.renderer,
    ...(event.web_entry !== null ? { webEntry: event.web_entry } : {}),
  }
}

/**
 * Navigation registry consumed by the sidebar, the breadcrumbs and the
 * command palette. It is updated exclusively by `ui.navigation.changed`
 * payloads (CUI-308) — there is no timer and no polling.
 */
export const useNavigationStore = defineStore('navigation', () => {
  const preferences = new LocalPreferenceStore()

  const views = ref<PluginView[]>([])
  const pluginStates = ref<Record<string, PluginState>>({})
  const pluginLabels = ref<Record<string, string>>({})
  const collapsedSections = ref<Record<string, boolean>>(
    preferences.read<Record<string, boolean>>(SECTIONS_KEY, {}),
  )
  const pendingPermissionRequests = ref(0)
  const pendingPluginRequests = ref<Record<string, number>>({})
  const ecosystemItems = ref<SearchItem[]>([])
  const visibilityFilter = ref<((item: SearchItem) => boolean) | null>(null)
  const lastHighlight = ref<string | null>(null)
  /**
   * 04-07 — views removed while the registry was live (CUI-504), bounded and
   * keyed by route (15-11: a plugin with several views removes them all; the
   * page the user is on must still find *its* removal). The routed page
   * checks it to replace a bare "not found" by the CUI-1505 banner +
   * replacement screen.
   */
  const removedViews = ref<Record<string, { view: PluginView; removedAt: number }>>({})
  /** Most recent removal (kept for the existing consumers/tests). */
  const lastRemovedView = computed<{ view: PluginView; removedAt: number } | null>(() => {
    const entries = Object.values(removedViews.value)
    if (entries.length === 0) return null
    return entries.reduce((a, b) => (a.removedAt >= b.removedAt ? a : b))
  })

  function removedViewFor(route: string): { view: PluginView; removedAt: number } | null {
    return removedViews.value[route] ?? null
  }

  let unsubscribe: Unsubscribe | null = null

  function pluginLabel(pluginId: string): string {
    return pluginLabels.value[pluginId] ?? humanizePluginId(pluginId)
  }

  function pluginState(pluginId: string): PluginState {
    return pluginStates.value[pluginId] ?? 'active'
  }

  function setPluginLabel(pluginId: string, label: string): void {
    if (!pluginId || !label.trim()) return
    pluginLabels.value = { ...pluginLabels.value, [pluginId]: label.trim() }
    views.value = views.value.map((view) =>
      view.pluginId === pluginId ? { ...view, pluginLabel: label.trim() } : view,
    )
  }

  function setPluginState(pluginId: string, state: PluginState): void {
    pluginStates.value = { ...pluginStates.value, [pluginId]: state }
  }

  function setViews(next: readonly PluginView[]): void {
    views.value = next.map((view) => ({
      ...view,
      pluginLabel: pluginLabels.value[view.pluginId] ?? view.pluginLabel,
    }))
    pluginStates.value = next.reduce<Record<string, PluginState>>((states, view) => {
      states[view.pluginId] = pluginStates.value[view.pluginId] ?? 'active'
      return states
    }, {})
  }

  /**
   * Apply one Core event. A view outside its plugin namespace or a plugin id
   * mismatch is rejected here too: double validation of CUI-313.
   */
  function applyEvent(raw: unknown): boolean {
    const event = parseNavigationEvent(raw)
    if (event === null) return false
    if (!event.view_id.startsWith(`${event.plugin_id}.`)) return false
    if (event.operation === 'added' && !isPluginRouteAllowed(event.route, event.plugin_id)) {
      return false
    }
    if (event.operation === 'removed') {
      const removed = views.value.find((view) => view.viewId === event.view_id)
      views.value = views.value.filter((view) => view.viewId !== event.view_id)
      // Retrait en direct (CUI-504/1505): immediate purge of the sidebar,
      // the palette and the routed page; the removed view is remembered so
      // the page the user is on can show the replacement screen.
      if (removed !== undefined) {
        const now = Date.now()
        const next = { ...removedViews.value, [removed.route]: { view: removed, removedAt: now } }
        // Bounded memory: the 8 most recent removals are enough to cover a
        // deactivation of a plugin with several views.
        removedViews.value = Object.fromEntries(
          Object.entries(next)
            .sort(([, a], [, b]) => b.removedAt - a.removedAt)
            .slice(0, 8),
        )
      }
      return true
    }
    const view = toPluginView(event)
    views.value = [
      ...views.value.filter(
        (candidate) => candidate.viewId !== view.viewId && candidate.route !== view.route,
      ),
      view,
    ]
    pluginStates.value = {
      ...pluginStates.value,
      [view.pluginId]: pluginStates.value[view.pluginId] ?? 'active',
    }
    return true
  }

  /** Subscribe to the future Core transport; returns the unsubscribe handle. */
  function connect(source: NavigationEventSource): Unsubscribe {
    unsubscribe?.()
    unsubscribe = source.subscribe((event) => {
      applyEvent(event)
    })
    return () => {
      unsubscribe?.()
      unsubscribe = null
    }
  }

  /**
   * 04-08 — hydrate the registry from the `GET /api/core/navigation`
   * snapshot before the live events are applied (DEC-T13: reconciliation
   * by GET, then live `ui.navigation.changed`; CUI-308). A late client
   * (page opened after the Core registered its views) sees the plugin
   * pages without waiting for a mutation.
   */
  function hydrate(
    snapshotViews: readonly {
      view_id: string
      plugin_id?: string
      label: string
      icon: string
      route: string
      section: string
      permission: string | null
      title: string | null
      description: string | null
      ui_version: string
      renderer?: 'declarative' | 'web'
      web_entry?: string | null
    }[],
    pluginStatesSnapshot: Record<string, PluginState> = {},
  ): void {
    setViews(
      snapshotViews.map((view) => ({
        viewId: view.view_id,
        pluginId: view.plugin_id ?? view.view_id.split('.')[0] ?? '',
        pluginLabel: humanizePluginId(view.plugin_id ?? view.view_id.split('.')[0] ?? ''),
        label: view.label,
        icon: view.icon,
        route: view.route,
        section: view.section,
        permission: view.permission,
        title: view.title,
        description: view.description,
        shortcuts: [],
        uiVersion: view.ui_version,
        renderer: view.renderer ?? 'declarative',
        ...(view.web_entry ? { webEntry: view.web_entry } : {}),
      })),
    )
    // Applied after setViews: the view projection rebuilds the states map
    // from the registered views only; the snapshot may carry states for
    // plugins without views (CUI-311 projections).
    for (const [pluginId, state] of Object.entries(pluginStatesSnapshot)) {
      pluginStates.value = { ...pluginStates.value, [pluginId]: state }
      pluginLabels.value = { ...pluginLabels.value, [pluginId]: humanizePluginId(pluginId) }
    }
  }

  function disconnect(): void {
    unsubscribe?.()
    unsubscribe = null
  }

  function registerSearchItems(items: readonly SearchItem[]): void {
    const known = new Set(ecosystemItems.value.map((item) => item.id))
    ecosystemItems.value = [...ecosystemItems.value, ...items.filter((item) => !known.has(item.id))]
  }

  function setVisibilityFilter(filter: ((item: SearchItem) => boolean) | null): void {
    visibilityFilter.value = filter
  }

  function toggleSection(sectionId: string): void {
    collapsedSections.value = {
      ...collapsedSections.value,
      [sectionId]: !(collapsedSections.value[sectionId] ?? false),
    }
    preferences.write(SECTIONS_KEY, collapsedSections.value)
  }

  function setSectionCollapsed(sectionId: string, collapsed: boolean): void {
    collapsedSections.value = { ...collapsedSections.value, [sectionId]: collapsed }
    preferences.write(SECTIONS_KEY, collapsedSections.value)
  }

  function isSectionCollapsed(sectionId: string): boolean {
    return collapsedSections.value[sectionId] ?? false
  }

  function setPendingPermissionRequests(count: number): void {
    pendingPermissionRequests.value = Math.max(0, Math.trunc(count))
  }

  function setPendingPluginRequests(pluginId: string, count: number): void {
    pendingPluginRequests.value = {
      ...pendingPluginRequests.value,
      [pluginId]: Math.max(0, Math.trunc(count)),
    }
  }

  function setLastHighlight(targetId: string | null): void {
    lastHighlight.value = targetId
  }

  /** All groups, including plugins disabled since registration (CUI-311). */
  const pluginGroups = computed<PluginGroup[]>(() => {
    const grouped = new Map<string, PluginView[]>()
    for (const view of views.value) {
      const list = grouped.get(view.pluginId) ?? []
      list.push(view)
      grouped.set(view.pluginId, list)
    }
    return [...grouped.entries()]
      .map(([pluginId, pluginViews]) => ({
        pluginId,
        label: pluginLabel(pluginId),
        state: pluginState(pluginId),
        views: [...pluginViews].sort((left, right) => left.label.localeCompare(right.label)),
      }))
      .sort((left, right) => left.label.localeCompare(right.label))
  })

  /** Sidebar projection: a disabled plugin's pages disappear immediately. */
  const activePluginGroups = computed(() =>
    pluginGroups.value.filter((group) => group.state === 'active'),
  )

  const hasPluginViews = computed(() => activePluginGroups.value.length > 0)

  function isVisible(item: SearchItem): boolean {
    return visibilityFilter.value === null ? true : visibilityFilter.value(item)
  }

  return {
    views,
    pluginStates,
    collapsedSections,
    pendingPermissionRequests,
    pendingPluginRequests,
    ecosystemItems,
    lastHighlight,
    lastRemovedView,
    removedViewFor,
    pluginGroups,
    activePluginGroups,
    hasPluginViews,
    pluginLabel,
    pluginState,
    setPluginLabel,
    setPluginState,
    setViews,
    hydrate,
    applyEvent,
    connect,
    disconnect,
    registerSearchItems,
    setVisibilityFilter,
    isVisible,
    toggleSection,
    setSectionCollapsed,
    isSectionCollapsed,
    setPendingPermissionRequests,
    setPendingPluginRequests,
    setLastHighlight,
  }
})
