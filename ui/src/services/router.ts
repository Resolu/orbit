/**
 * Minimal homegrown router for the Core UI (CUI-312..315).
 *
 * Why not vue-router: the route table is bounded and fully owned by the Core
 * (12 native roots + one plugin namespace). A ~150-line resolver keeps the
 * native-root reservation (CUI-313) and deep-link parsing explicit, adds no
 * dependency to the UI Host and works in unit tests without installing a Vue
 * plugin. History integration is limited to `pushState`/`popstate`.
 */
import type { TranslationKey } from '@/i18n'
import type { IconName } from '@/icons/registry'
import type { PluginView, ResolvedRoute, RouteName } from '@/types/navigation'

export interface NativeRouteDefinition {
  name: RouteName
  pattern: string
  segments: readonly string[]
  labelKey: TranslationKey
  icon: IconName
  /** Sidebar entry this page belongs to; null for detail/error pages. */
  navRoot: string | null
}

const define = (
  name: RouteName,
  pattern: string,
  labelKey: TranslationKey,
  icon: IconName,
  navRoot: string | null,
): NativeRouteDefinition => ({
  name,
  pattern,
  segments: pattern.split('/').filter(Boolean),
  labelKey,
  icon,
  navRoot,
})

/** Route table of CUI-312, most specific patterns first. */
export const NATIVE_ROUTES: readonly NativeRouteDefinition[] = [
  define('dashboard', '/dashboard', 'nav.item.dashboard', 'dashboard', '/dashboard'),
  define('plugins', '/plugins', 'nav.item.plugins', 'plugins', '/plugins'),
  define('plugin-detail', '/plugins/:id', 'nav.item.plugins', 'plugins', '/plugins'),
  define('tools', '/tools', 'nav.item.tools', 'tools', '/tools'),
  define('tool-detail', '/tools/:provider/:name', 'nav.item.tools', 'tools', '/tools'),
  define('capabilities', '/capabilities', 'nav.item.capabilities', 'capabilities', '/capabilities'),
  define(
    'capability-detail',
    '/capabilities/:ref',
    'nav.item.capabilities',
    'capabilities',
    '/capabilities',
  ),
  define('permissions', '/permissions', 'nav.item.permissions', 'permissions', '/permissions'),
  define(
    'permission-detail',
    '/permissions/:grantId',
    'nav.item.permissions',
    'permissions',
    '/permissions',
  ),
  define('api', '/api', 'nav.item.api', 'api', '/api'),
  define('api-route', '/api/:pluginId/:apiName/v:version', 'nav.item.api', 'api', '/api'),
  define('mcp', '/mcp', 'nav.item.mcp', 'mcp', '/mcp'),
  define('monitoring', '/monitoring', 'nav.item.monitoring', 'monitoring', '/monitoring'),
  define('logs', '/logs', 'nav.item.logs', 'logs', '/logs'),
  define(
    'notifications',
    '/notifications',
    'nav.item.notifications',
    'notifications',
    '/notifications',
  ),
  define('settings', '/settings', 'nav.item.settings', 'settings', '/settings'),
  define('settings-category', '/settings/:category', 'nav.item.settings', 'settings', '/settings'),
  define('not-authorized', '/not-authorized', 'page.notAuthorized.title', 'lock', null),
]

/** Root routes shown in the sidebar and the palette "Views" group. */
export const NATIVE_ROOT_ROUTES: readonly NativeRouteDefinition[] = NATIVE_ROUTES.filter(
  (route) => route.pattern === route.navRoot,
)

/** Native roots are reserved: no plugin view may resolve there (CUI-313). */
export const RESERVED_NATIVE_ROOTS: readonly string[] = NATIVE_ROOT_ROUTES.map(
  (route) => route.segments[0] ?? '',
).filter(Boolean)

const PLUGIN_ROUTE_PREFIX = '/plugins/'

/** Split a full path into a normalized pathname and its query string. */
export function splitFullPath(fullPath: string): { path: string; search: string } {
  const raw = fullPath.trim() || '/'
  const hashIndex = raw.indexOf('#')
  const withoutHash = hashIndex >= 0 ? raw.slice(0, hashIndex) : raw
  const queryIndex = withoutHash.indexOf('?')
  const pathPart = queryIndex >= 0 ? withoutHash.slice(0, queryIndex) : withoutHash
  const search = queryIndex >= 0 ? withoutHash.slice(queryIndex + 1) : ''
  return { path: normalizePath(pathPart), search }
}

/** Normalize a pathname: leading slash, no duplicate/trailing slash. */
export function normalizePath(path: string): string {
  let value = path.trim()
  if (!value.startsWith('/')) value = `/${value}`
  const segments = value.split('/').filter(Boolean)
  const normalized = `/${segments.join('/')}`
  return normalized === '' ? '/' : normalized
}

/** Normalize a pathname + query while preserving an explicitly empty query. */
export function normalizeFullPath(fullPath: string): string {
  const { path, search } = splitFullPath(fullPath)
  return search ? `${path}?${search}` : path
}

export function parseQuery(search: string): Record<string, string> {
  const query: Record<string, string> = {}
  const params = new URLSearchParams(search)
  params.forEach((value, key) => {
    query[key] = value
  })
  return query
}

function matchSegments(
  pattern: readonly string[],
  segments: readonly string[],
): Record<string, string> | null {
  if (pattern.length !== segments.length) return null
  const params: Record<string, string> = {}
  for (let index = 0; index < pattern.length; index += 1) {
    const expected = pattern[index]
    const actual = segments[index]
    if (expected === undefined || actual === undefined) return null
    if (expected.startsWith('v:') && !/^v\d+$/.test(actual)) return null
    if (expected.startsWith(':')) {
      if (actual.length === 0) return null
      params[expected.slice(1)] = decodeURIComponent(actual)
    } else if (expected.startsWith('v:')) {
      params[expected.slice(2)] = decodeURIComponent(actual.slice(1))
    } else if (expected !== actual) {
      return null
    }
  }
  return params
}

function nativeMatch(
  pathname: string,
): { route: NativeRouteDefinition; params: Record<string, string> } | null {
  const segments = pathname.split('/').filter(Boolean)
  for (const route of NATIVE_ROUTES) {
    const params = matchSegments(route.segments, segments)
    if (params !== null) return { route, params }
  }
  return null
}

/**
 * CUI-313 double validation on the UI side: a plugin view is acceptable only
 * under `/plugins/<plugin-id>/…`, and never on a reserved native root.
 */
export function isPluginRouteAllowed(route: string, pluginId: string): boolean {
  if (!pluginId || pluginId.includes('/') || pluginId.includes('..')) return false
  const { path } = splitFullPath(route)
  if (path !== route.trim()) return false
  if (!path.startsWith(`${PLUGIN_ROUTE_PREFIX}${pluginId}/`)) return false
  const segments = path.split('/').filter(Boolean)
  if (segments.length < 3) return false
  if (segments[0] !== 'plugins' || segments[1] !== pluginId) return false
  if (segments.some((segment) => segment === '..' || segment === '.')) return false
  return true
}

export function resolvePath(fullPath: string, views: readonly PluginView[]): ResolvedRoute {
  const { path, search } = splitFullPath(fullPath)
  const query = parseQuery(search)

  const native = nativeMatch(path)
  if (native !== null) {
    return {
      name: native.route.name,
      path,
      fullPath: search ? `${path}?${search}` : path,
      query,
      params: native.params,
      navRoot: native.route.navRoot,
      native: true,
    }
  }

  if (path.startsWith('/plugins/')) {
    const view = views.find((candidate) => candidate.route === path)
    const segments = path.split('/').filter(Boolean)
    const pluginId = segments[1] ?? ''
    if (
      view !== undefined &&
      view.pluginId === pluginId &&
      isPluginRouteAllowed(view.route, view.pluginId)
    ) {
      return {
        name: 'plugin-view',
        path,
        fullPath: search ? `${path}?${search}` : path,
        query,
        params: { pluginId, view: segments.slice(2).join('/') },
        navRoot: '/plugins',
        view,
        native: false,
      }
    }
  }

  return {
    name: 'not-found',
    path,
    fullPath: search ? `${path}?${search}` : path,
    query,
    params: {},
    navRoot: null,
    native: false,
  }
}

export function routeDefinition(name: RouteName): NativeRouteDefinition | undefined {
  return NATIVE_ROUTES.find((route) => route.name === name)
}

/** Breadcrumb/title helper for native detail routes (e.g. a tool name). */
export function routeDetailLabel(route: ResolvedRoute): string | null {
  switch (route.name) {
    case 'plugin-detail':
      return route.params['id'] ?? null
    case 'tool-detail':
      return route.params['name'] ?? null
    case 'capability-detail':
      return route.params['ref'] ?? null
    case 'permission-detail':
      return route.params['grantId'] ?? null
    case 'api-route':
      return route.params['apiName'] ?? null
    case 'settings-category':
      return route.params['category'] ?? null
    default:
      return null
  }
}
