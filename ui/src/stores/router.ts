import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { translate } from '@/i18n'
import type { TranslationKey } from '@/i18n'
import { LocalPreferenceStore } from '@/services/preferences'
import {
  normalizeFullPath,
  resolvePath,
  routeDefinition,
  routeDetailLabel,
} from '@/services/router'
import { settingsCategory } from '@/services/settings'
import { useNavigationStore } from '@/stores/navigation'
import type { BreadcrumbItem, ResolvedRoute, RouteName, ViewContext } from '@/types/navigation'

const CONTEXT_PREFIX = 'navigation.context.'

const PAGE_LABELS: Partial<Record<RouteName, TranslationKey>> = {
  'not-found': 'page.notFound.title',
  'not-authorized': 'page.notAuthorized.title',
}

/** Initial URL: `/` means the default dashboard, everything else is a deep link. */
export function currentLocationPath(): string {
  if (typeof window === 'undefined') return '/dashboard'
  const path = `${window.location.pathname}${window.location.search}`
  if (path === '' || path === '/') return '/dashboard'
  return path
}

interface SetPathOptions {
  history?: 'push' | 'replace' | 'none'
}

/**
 * Homegrown router (CUI-312..315). See `services/router.ts` for the rationale:
 * the route table is finite and fully owned by the Core, so a small resolver
 * avoids a dependency while keeping native-root reservation explicit.
 */
export const useRouterStore = defineStore('router', () => {
  const navigation = useNavigationStore()
  const preferences = new LocalPreferenceStore()

  const path = ref('/dashboard')
  let listening = false
  let navigationGuard: ((next: string) => boolean) | null = null

  /**
   * Install an in-app navigation guard (prompt 04-11, CUI-1402): returning
   * `false` cancels the navigation so a page can ask before discarding
   * unsaved work. The returned function unregisters it.
   */
  function setGuard(guard: ((next: string) => boolean) | null): () => void {
    navigationGuard = guard
    return () => {
      if (navigationGuard === guard) navigationGuard = null
    }
  }

  const route = computed<ResolvedRoute>(() => resolvePath(path.value, navigation.views))

  function writeHistory(next: string, mode: 'push' | 'replace' | 'none'): void {
    if (mode === 'none' || typeof window === 'undefined') return
    try {
      if (mode === 'push') window.history.pushState({ path: next }, '', next)
      else window.history.replaceState({ path: next }, '', next)
    } catch {
      // Sandboxed/embedded hosts may forbid history; in-memory routing still works.
    }
  }

  function setPath(next: string, options: SetPathOptions = {}): void {
    const normalized = normalizeFullPath(next)
    if (normalized === path.value) return
    if (navigationGuard !== null && !navigationGuard(normalized)) return
    path.value = normalized
    writeHistory(normalized, options.history ?? 'none')
  }

  function navigate(next: string, options: SetPathOptions = {}): void {
    setPath(next, { history: options.history ?? 'push' })
  }

  function syncFromLocation(): void {
    path.value = currentLocationPath()
  }

  function listen(): void {
    if (listening) return
    window.addEventListener('popstate', syncFromLocation)
    listening = true
  }

  function stop(): void {
    if (!listening) return
    window.removeEventListener('popstate', syncFromLocation)
    listening = false
  }

  function saveContext(target: string, context: ViewContext): void {
    preferences.write(`${CONTEXT_PREFIX}${normalizeFullPath(target)}`, context)
  }

  function readContext(target: string): ViewContext {
    return preferences.read<ViewContext>(`${CONTEXT_PREFIX}${normalizeFullPath(target)}`, {})
  }

  function saveScroll(target: string, scroll: number): void {
    saveContext(target, { ...readContext(target), scroll })
  }

  function categoryLabel(slug: string): string {
    const category = settingsCategory(slug)
    return category ? translate(category.labelKey) : slug
  }

  const breadcrumbs = computed<BreadcrumbItem[]>(() => {
    const current = route.value
    const definition = routeDefinition(current.name)
    const root = (name: RouteName, path: string): BreadcrumbItem => ({
      label: translate(routeDefinition(name)?.labelKey ?? 'nav.item.dashboard'),
      to: path,
    })

    if (current.name === 'not-found' || current.name === 'not-authorized') {
      return [{ label: translate(PAGE_LABELS[current.name] ?? 'page.notFound.title') }]
    }

    if (current.name === 'plugin-view' && current.view) {
      const view = current.view
      return [
        root('plugins', '/plugins'),
        {
          label: navigation.pluginLabel(view.pluginId),
          to: `/plugins/${view.pluginId}`,
        },
        { label: view.title || view.label },
      ]
    }

    if (current.name === 'plugin-detail') {
      const pluginId = current.params['id'] ?? ''
      return [root('plugins', '/plugins'), { label: navigation.pluginLabel(pluginId) }]
    }

    if (current.name === 'settings-category') {
      const slug = current.params['category'] ?? ''
      return [root('settings', '/settings'), { label: categoryLabel(slug) }]
    }

    if (current.name === 'tool-detail') {
      return [root('tools', '/tools'), { label: routeDetailLabel(current) ?? '' }]
    }
    if (current.name === 'capability-detail') {
      return [root('capabilities', '/capabilities'), { label: routeDetailLabel(current) ?? '' }]
    }
    if (current.name === 'permission-detail') {
      return [root('permissions', '/permissions'), { label: routeDetailLabel(current) ?? '' }]
    }
    if (current.name === 'api-route') {
      const version = current.params['version'] ?? ''
      const label = `${current.params['pluginId'] ?? ''} / ${current.params['apiName'] ?? ''}${
        version ? ` / v${version}` : ''
      }`
      return [root('api', '/api'), { label }]
    }

    if (definition) {
      return [{ label: translate(definition.labelKey) }]
    }
    return [{ label: translate('nav.item.dashboard') }]
  })

  const title = computed(() => breadcrumbs.value.at(-1)?.label ?? translate('app.title'))

  return {
    path,
    route,
    breadcrumbs,
    title,
    setPath,
    setGuard,
    navigate,
    syncFromLocation,
    listen,
    stop,
    saveContext,
    readContext,
    saveScroll,
  }
})
