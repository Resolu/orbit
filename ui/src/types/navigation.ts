/**
 * Navigation, routing and search domain types (04-03).
 *
 * The Core owns the navigation data (UiBridge, 03-02); the UI Host only
 * consumes the `ui.navigation.changed` payload and never renders plugin
 * content at this stage (CUI-1502).
 */
import type { IconName } from '@/icons/registry'
import type { TranslationKey } from '@/i18n'

/**
 * Rendering mode of a plugin view (15-01 §3.1, WEB-001). `declarative` lets
 * the Host render an `orbit.view/N` descriptor; `web` mounts the plugin's
 * own assets in a sandboxed iframe (15-04). A view without a renderer is
 * declarative.
 */
export type ViewRenderer = 'declarative' | 'web'

/** Payload published by `UiBridge` on every navigation mutation (03-02). */
export interface NavigationEventPayload {
  operation: 'added' | 'removed'
  plugin_id: string
  view_id: string
  label: string
  icon: string | null
  route: string
  section: string
  permission: string | null
  title: string | null
  description: string | null
  shortcuts: readonly string[]
  ui_version: string
  /** Rendering mode (15-02); absent in pre-15 payloads means declarative. */
  renderer: ViewRenderer
  /** Entry page relative to the asset root for a web view, else null. */
  web_entry: string | null
}

/** Navigation-only projection of one registered plugin view (CUI-1502). */
export interface PluginView {
  viewId: string
  pluginId: string
  /** Display name of the plugin; falls back to the plugin id until 04-04. */
  pluginLabel: string
  label: string
  icon: string | null
  route: string
  section: string
  permission: string | null
  title: string | null
  description: string | null
  shortcuts: readonly string[]
  uiVersion: string
  /** Rendering mode (15-02); a missing value is declarative. */
  renderer?: ViewRenderer
  /** Entry page relative to the asset root for a web view. */
  webEntry?: string
}

/** Installed-plugin object shown in the palette "Objects" group. */
export interface PluginObject {
  pluginId: string
  label: string
  state: 'active' | 'disabled'
  viewCount: number
}

export type PluginState = 'active' | 'disabled'

/** Views of one plugin, sorted by display name (CUI-302). */
export interface PluginGroup {
  pluginId: string
  label: string
  views: PluginView[]
  state: PluginState
}

export type RouteName =
  | 'dashboard'
  | 'plugins'
  | 'plugin-detail'
  | 'plugin-view'
  | 'tools'
  | 'tool-detail'
  | 'capabilities'
  | 'capability-detail'
  | 'permissions'
  | 'permission-detail'
  | 'api'
  | 'api-route'
  | 'mcp'
  | 'monitoring'
  | 'logs'
  | 'notifications'
  | 'settings'
  | 'settings-category'
  | 'not-authorized'
  | 'not-found'

export interface ResolvedRoute {
  name: RouteName
  /** Pathname only, normalized without a trailing slash. */
  path: string
  /** Pathname plus query string. */
  fullPath: string
  query: Record<string, string>
  params: Record<string, string>
  /** Sidebar entry that owns this page, or null for detail/error pages. */
  navRoot: string | null
  /** Set for `plugin-view` routes only. */
  view?: PluginView
  /** Native page root of CUI-312 (never a plugin namespace). */
  native: boolean
}

export interface BreadcrumbItem {
  label: string
  /** Absent on the current level: CRUMB-001 forbids a link there. */
  to?: string
}

/** Five ordered palette groups (SEARCH-002, CUI-307). */
export type SearchGroupId = 'views' | 'actions' | 'objects' | 'ecosystem' | 'settings'

export interface SearchItem {
  id: string
  group: SearchGroupId
  label: string
  icon: IconName
  pathLabel: string
  keywords: string
  targetId: string
  description?: string
  subtitle?: string
  path?: string
  shortcut?: string
  disabled?: boolean
  disabledReason?: string
  replacementAction?: 'activate-plugin'
  pluginId?: string
  commandId?: string
  context?: ViewContext
  /** UI-EVOL-03 / CUI-317: declared permission; absence means visible. */
  permission?: string | null
}

export interface SearchGroup {
  id: SearchGroupId
  labelKey: TranslationKey
  items: SearchItem[]
  total: number
}

export type PaletteMode = 'all' | 'views'

export interface ShortcutDefinition {
  id: string
  /** Canonical key notation, e.g. `mod+k`, `g d`, `?`, `escape`. */
  keys: string
  labelKey: TranslationKey
  group: 'global' | 'navigation' | 'lists'
}

export interface ViewTabItem {
  id: string
  label: string
  badge?: number
  error?: boolean
}

export interface ViewContext {
  tab?: string
  filters?: Record<string, string>
  scroll?: number
}

export interface SettingCategory {
  slug: string
  labelKey: TranslationKey
  icon: IconName
}

/** Shown in the sidebar header. 04-04 exposes the authoritative Core version. */
export const CORE_VERSION = '0.1.0'

/** Core sidebar order is fixed (CUI-302): plugins never reorder these entries. */
export interface SidebarItemDefinition {
  id: string
  path: string
  labelKey: TranslationKey
  icon: IconName
  /** Key of the pending-request counter, when this entry owns one (CUI-304). */
  badge?: 'permissions' | 'plugin'
}

export interface SidebarSectionDefinition {
  id: string
  labelKey: TranslationKey
  items: readonly SidebarItemDefinition[]
}
