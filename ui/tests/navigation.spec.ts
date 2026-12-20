import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent, h, nextTick, ref } from 'vue'
import { describe, expect, it } from 'vitest'

import AppShell from '@/components/AppShell.vue'
import SecondaryNavigation from '@/components/navigation/SecondaryNavigation.vue'
import { useEscapeLayer } from '@/composables/useEscapeLayer'
import { translate } from '@/i18n'
import {
  ACTIVE_SHORTCUTS,
  CORE_SIDEBAR_SECTIONS,
  PALETTE_ACTIONS,
  SETTINGS_SIDEBAR_ITEM,
} from '@/services/navigation-model'
import { isPluginRouteAllowed, normalizePath, resolvePath } from '@/services/router'
import { SETTINGS_CATEGORIES } from '@/services/settings'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { NavigationEventPayload, SearchItem, ViewTabItem } from '@/types/navigation'
import { healthyReport, jsonFetch } from './helpers'

function navEvent(
  pluginId: string,
  view: string,
  route: string,
  label: string,
  extra: Partial<NavigationEventPayload> = {},
): NavigationEventPayload {
  return {
    operation: 'added',
    plugin_id: pluginId,
    view_id: `${pluginId}.${view}`,
    label,
    icon: 'bot',
    route,
    section: 'main',
    permission: null,
    title: null,
    description: null,
    shortcuts: [],
    ui_version: '1.0.0',
    renderer: 'declarative',
    web_entry: null,
    ...extra,
  }
}

const agents = navEvent('orbit-agents', 'agents', '/plugins/orbit-agents/agents', 'Agents')
const repositories = navEvent(
  'github-connector',
  'repositories',
  '/plugins/github-connector/repositories',
  'Repositories',
)
const pullRequests = navEvent(
  'github-connector',
  'pull-requests',
  '/plugins/github-connector/pull-requests',
  'Pull Requests',
)
const issues = navEvent('github-connector', 'issues', '/plugins/github-connector/issues', 'Issues')
const zetaAlpha = navEvent('zeta', 'alpha', '/plugins/zeta/alpha', 'Alpha')
const zetaBeta = navEvent('zeta', 'beta', '/plugins/zeta/beta', 'Beta')

const PLUGIN_EVENTS = [agents, repositories, pullRequests, issues, zetaAlpha, zetaBeta]

async function mountShell(
  options: {
    path?: string
    events?: NavigationEventPayload[]
    source?: { subscribe: (handler: (event: NavigationEventPayload) => void) => () => void }
    snapshot?: {
      views: {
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
      }[]
      plugins?: Record<string, 'active' | 'disabled'>
    } | null
  } = {},
) {
  const wrapper = mount(AppShell, {
    props: {
      fetchImpl: jsonFetch(healthyReport),
      path: options.path ?? '/dashboard',
      navigationEvents: options.events ?? [],
      navigationSnapshot:
        options.snapshot === undefined
          ? () => Promise.resolve(null)
          : options.snapshot === null
            ? null
            : () =>
                Promise.resolve({
                  views: options.snapshot?.views ?? [],
                  plugins: options.snapshot?.plugins ?? {},
                }),
      ...(options.source ? { navigationSource: options.source } : {}),
    },
  })
  await flushPromises()
  return wrapper
}

interface KeyOptions {
  ctrlKey?: boolean
  metaKey?: boolean
  shiftKey?: boolean
  altKey?: boolean
}

async function press(key: string, options: KeyOptions = {}): Promise<void> {
  document.dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options }),
  )
  await nextTick()
}

async function openViaShortcut(wrapper: ReturnType<typeof mount>): Promise<void> {
  await press('k', { ctrlKey: true })
  await flushPromises()
  expect(wrapper.find('[data-testid="command-palette"]').exists()).toBe(true)
}

describe('primary navigation (CUI-301..305, SIDEBAR-001..006)', () => {
  it('keeps the five fixed Core sections in order and appends PLUGINS before Settings', async () => {
    const wrapper = await mountShell({ events: PLUGIN_EVENTS })

    const sections = wrapper
      .findAll('[data-nav-section]')
      .map((node) => node.attributes('data-nav-section'))
    expect(sections).toEqual(['general', 'ecosystem', 'access', 'system', 'plugins', 'settings'])

    const ecosystem = wrapper
      .findAll('[data-nav-section="ecosystem"] .sidebar-item__label')
      .map((node) => node.text())
    expect(ecosystem).toEqual(['Plugins', 'Tools', 'Capabilities'])

    expect(wrapper.find('[data-nav-section="settings"]').text()).toContain('Settings')
  })

  it('sorts plugin sections by display name and applies the PLUGIN-NAV-002 threshold', async () => {
    const wrapper = await mountShell({ events: PLUGIN_EVENTS })

    const grouped = wrapper
      .findAll('[data-plugin-section]')
      .map((node) => node.attributes('data-plugin-section'))
    expect(grouped).toEqual(['github-connector'])
    expect(
      wrapper.find('[data-plugin-section="github-connector"] .sidebar-plugin-group__label').text(),
    ).toBe('Github Connector')

    const direct = wrapper
      .findAll('[data-plugin-group]')
      .map((node) => node.attributes('data-plugin-group'))
    expect(direct).toEqual(['orbit-agents', 'zeta'])
    expect(wrapper.find('[data-plugin-group="zeta"]').text()).toContain('Alpha')
    expect(wrapper.find('[data-plugin-group="zeta"]').text()).toContain('Beta')
  })

  it('omits PLUGINS when no plugin declares a view, then follows the event source', async () => {
    const bus: { emit: ((event: NavigationEventPayload) => void) | null } = { emit: null }
    const source = {
      subscribe(handler: (event: NavigationEventPayload) => void) {
        bus.emit = handler
        return () => {
          bus.emit = null
        }
      },
    }
    const wrapper = await mountShell({ source })
    expect(wrapper.find('[data-nav-section="plugins"]').exists()).toBe(false)

    bus.emit?.(agents)
    await nextTick()
    expect(wrapper.find('[data-nav-section="plugins"]').exists()).toBe(true)
    expect(wrapper.find('[data-plugin-group="orbit-agents"]').text()).toContain('Agents')

    bus.emit?.({ ...agents, operation: 'removed' })
    await nextTick()
    expect(wrapper.find('[data-nav-section="plugins"]').exists()).toBe(false)
  })

  it('persists the collapsed state of each Core section across a reload', async () => {
    const wrapper = await mountShell()
    const header = wrapper.find('[data-nav-section="ecosystem"] .sidebar-section__header')
    await header.trigger('click')
    expect(header.attributes('aria-expanded')).toBe('false')

    const stored = JSON.parse(
      window.localStorage.getItem('orbit.ui.navigation.sections') ?? '{}',
    ) as Record<string, boolean>
    expect(stored['ecosystem']).toBe(true)

    setActivePinia(createPinia())
    const reloaded = await mountShell()
    expect(
      reloaded
        .find('[data-nav-section="ecosystem"] .sidebar-section__header')
        .attributes('aria-expanded'),
    ).toBe('false')
  })

  it('marks the owning entry and the current page and supports Cmd/Ctrl+B', async () => {
    const wrapper = await mountShell({ path: '/tools' })
    expect(wrapper.find('[data-nav-path="/tools"] a').attributes('aria-current')).toBe('page')

    expect(wrapper.find('.orbit-shell').attributes('data-sidebar-collapsed')).toBe('false')
    await press('b', { ctrlKey: true })
    expect(wrapper.find('.orbit-shell').attributes('data-sidebar-collapsed')).toBe('true')
    expect(wrapper.find('.sidebar-item__link--collapsed').exists()).toBe(true)
    await press('b', { ctrlKey: true })
    expect(wrapper.find('.orbit-shell').attributes('data-sidebar-collapsed')).toBe('false')
  })
})

describe('internal routing (CUI-312..315, CRUMB-001..003)', () => {
  it('resolves every native route of CUI-312 and rejects unknown routes', () => {
    const cases: Array<[string, string]> = [
      ['/dashboard', 'dashboard'],
      ['/plugins', 'plugins'],
      ['/plugins/github-connector', 'plugin-detail'],
      ['/tools', 'tools'],
      ['/tools/core/lint', 'tool-detail'],
      ['/capabilities', 'capabilities'],
      ['/capabilities/tool:core:lint', 'capability-detail'],
      ['/permissions', 'permissions'],
      ['/permissions/grant-1', 'permission-detail'],
      ['/api', 'api'],
      ['/api/core/health/v1', 'api-route'],
      ['/mcp', 'mcp'],
      ['/monitoring', 'monitoring'],
      ['/logs', 'logs'],
      ['/notifications', 'notifications'],
      ['/settings', 'settings'],
      ['/settings/general', 'settings-category'],
      ['/not-authorized', 'not-authorized'],
    ]
    for (const [path, name] of cases) {
      expect(resolvePath(path, []).name, path).toBe(name)
    }
    expect(normalizePath('plugins//foo/')).toBe('/plugins/foo')
    expect(resolvePath('/does-not-exist', []).name).toBe('not-found')
  })

  it('deep-links a registered plugin view', async () => {
    const wrapper = await mountShell({
      path: '/plugins/orbit-agents/agents',
      events: [agents],
    })
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('plugin-view')
    expect(wrapper.find('[data-page="plugin-view"]').text()).toContain('Agents')
  })

  it('shows the native Not found page for an unknown deep link', async () => {
    const wrapper = await mountShell({ path: '/unknown/route' })
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('not-found')
    expect(wrapper.find('[data-page="not-found"]').text()).toContain('Page not found')
    expect(wrapper.find('[data-page="not-found"] button').text()).toContain('Go to Dashboard')
  })

  it('shows the documented Not authorized placeholder', async () => {
    const wrapper = await mountShell({ path: '/not-authorized' })
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('not-authorized')
    expect(wrapper.find('[data-page="not-authorized"]').text()).toContain('Not authorized')
    expect(wrapper.find('[data-placeholder-badge]').text()).toContain('Placeholder')
  })

  it('rejects a plugin view on a reserved native root (CUI-313)', async () => {
    expect(isPluginRouteAllowed('/dashboard', 'evil')).toBe(false)
    expect(isPluginRouteAllowed('/plugins/other/dashboard', 'evil')).toBe(false)
    expect(isPluginRouteAllowed('/plugins/evil/dashboard', 'evil')).toBe(true)

    const wrapper = await mountShell({
      path: '/dashboard',
      events: [navEvent('evil', 'dashboard', '/dashboard', 'Evil')],
    })
    expect(useNavigationStore().views).toHaveLength(0)
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('dashboard')
  })

  it('builds plugin breadcrumbs with the plugin as an intermediate link', async () => {
    const wrapper = await mountShell({
      path: '/plugins/github-connector/repositories',
      events: [repositories],
    })
    const crumbs = wrapper.findAll('nav[aria-label="Breadcrumb"] li')
    expect(crumbs.map((node) => node.text())).toEqual([
      'Plugins/',
      'Github Connector/',
      'Repositories',
    ])
    expect(crumbs[0]?.find('a').attributes('href')).toBe('/plugins')
    expect(crumbs[1]?.find('a').attributes('href')).toBe('/plugins/github-connector')
    expect(crumbs[2]?.find('[aria-current="page"]').exists()).toBe(true)
    expect(crumbs[2]?.find('a').exists()).toBe(false)
  })

  it('persists and restores the scroll context of a deep link', async () => {
    const wrapper = await mountShell()
    const area = wrapper.find('.fade-scroll-area').element as HTMLElement
    area.scrollTop = 240

    const router = useRouterStore()
    router.navigate('/plugins')
    await nextTick()
    await nextTick()

    const stored = JSON.parse(
      window.localStorage.getItem('orbit.ui.navigation.context./dashboard') ?? '{}',
    ) as { scroll?: number }
    expect(stored.scroll).toBe(240)

    router.navigate('/dashboard')
    await nextTick()
    await nextTick()
    expect(area.scrollTop).toBe(240)
  })
})

describe('command palette (SEARCH-001..004, CUI-307/308/311)', () => {
  it('opens from Cmd/Ctrl+K and the header button with five ordered groups capped at five', async () => {
    const navigation = useNavigationStore()
    const ecosystemItem: SearchItem = {
      id: 'ecosystem:lint',
      group: 'ecosystem',
      label: 'lint',
      icon: 'tools',
      pathLabel: 'Ecosystem',
      keywords: 'lint tool',
      targetId: 'tool:lint',
      path: '/tools/core/lint',
    }
    navigation.registerSearchItems([ecosystemItem])
    const wrapper = await mountShell({ events: PLUGIN_EVENTS })

    await openViaShortcut(wrapper)
    const groups = wrapper
      .findAll('[data-palette-group]')
      .map((node) => node.attributes('data-palette-group'))
    expect(groups).toEqual(['views', 'actions', 'objects', 'ecosystem', 'settings'])

    for (const group of groups) {
      expect(
        wrapper.findAll(`[data-palette-group="${group}"] .palette-item`).length,
      ).toBeLessThanOrEqual(5)
    }

    await press('Escape')
    await flushPromises()
    expect(wrapper.find('[data-testid="command-palette"]').exists()).toBe(false)

    await wrapper.find('header [data-slot="search"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="command-palette"]').exists()).toBe(true)
  })

  it('fuzzy-matches a view and keeps the query and selection when reopened', async () => {
    const wrapper = await mountShell({ events: PLUGIN_EVENTS })
    await openViaShortcut(wrapper)
    const input = wrapper.find('.command-palette__input')
    await input.setValue('dash')
    expect(wrapper.find('[data-palette-group="views"] .palette-item').text()).toContain('Dashboard')

    await input.setValue('')
    await input.trigger('keydown', { key: 'ArrowDown' })
    const preserved = input.attributes('aria-activedescendant')
    expect(preserved).toBeTruthy()

    await press('Escape')
    await flushPromises()
    await wrapper.find('header [data-slot="search"]').trigger('click')
    await flushPromises()

    const reopened = wrapper.find('.command-palette__input')
    expect((reopened.element as HTMLInputElement).value).toBe('')
    expect(reopened.attributes('aria-activedescendant')).toBe(preserved)
  })

  it('navigates with Enter, wraps around, and directly highlights the target', async () => {
    const wrapper = await mountShell()
    await openViaShortcut(wrapper)
    const input = wrapper.find('.command-palette__input')

    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await nextTick()
    await nextTick()

    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('plugins')
    expect(wrapper.find('[data-search-target="plugins"].orbit-search-highlight').exists()).toBe(
      true,
    )
    expect(wrapper.find('[data-search-target="plugins"].orbit-search-selected').exists()).toBe(true)

    await openViaShortcut(wrapper)
    const reopened = wrapper.find('.command-palette__input')
    await reopened.trigger('keydown', { key: 'ArrowUp' })
    expect(reopened.attributes('aria-activedescendant')).toBeTruthy()
  })

  it('limits Cmd/Ctrl+P to the Views group', async () => {
    const wrapper = await mountShell({ events: PLUGIN_EVENTS })
    await press('p', { ctrlKey: true })
    await flushPromises()
    const groups = wrapper
      .findAll('[data-palette-group]')
      .map((node) => node.attributes('data-palette-group'))
    expect(groups).toEqual(['views'])
    expect(wrapper.find('[role="dialog"]').attributes('aria-label')).toBe('Search views')
  })

  it('rebuilds the index from navigation events without polling', async () => {
    const bus: { emit: ((event: NavigationEventPayload) => void) | null } = { emit: null }
    const source = {
      subscribe(handler: (event: NavigationEventPayload) => void) {
        bus.emit = handler
        return () => {
          bus.emit = null
        }
      },
    }
    const wrapper = await mountShell({ events: [agents], source })
    await openViaShortcut(wrapper)
    const input = wrapper.find('.command-palette__input')
    await input.setValue('agents')
    expect(wrapper.find('[data-search-item="view:orbit-agents.agents"]').exists()).toBe(true)

    bus.emit?.({ ...agents, operation: 'removed' })
    await nextTick()
    await flushPromises()
    expect(wrapper.find('[data-search-item="view:orbit-agents.agents"]').exists()).toBe(false)

    bus.emit?.({ ...agents, operation: 'added' })
    await nextTick()
    await flushPromises()
    expect(wrapper.find('[data-search-item="view:orbit-agents.agents"]').exists()).toBe(true)
  })

  it('shows a disabled plugin result with a tooltip and an activation action (CUI-311)', async () => {
    const wrapper = await mountShell({ events: [agents] })
    const navigation = useNavigationStore()
    navigation.setPluginState('orbit-agents', 'disabled')
    await nextTick()

    await openViaShortcut(wrapper)
    await wrapper.find('.command-palette__input').setValue('agents')

    const item = wrapper.find('[data-search-item="view:orbit-agents.agents"]')
    expect(item.classes()).toContain('palette-item--disabled')
    expect(item.attributes('title')).toContain('Plugin disabled')
    const activate = item.find('[data-action="activate-plugin"]')
    expect(activate.exists()).toBe(true)

    await activate.trigger('click')
    await nextTick()
    expect(navigation.pluginState('orbit-agents')).toBe('active')
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('plugin-view')
  })
})

describe('keyboard shortcuts and help (KEYB-001..004)', () => {
  it('lists every active shortcut, grouped, and closes one layer at a time', async () => {
    const wrapper = await mountShell()
    await press('?', { shiftKey: true })
    await flushPromises()

    const help = wrapper.find('[data-testid="keyboard-help"]')
    expect(help.exists()).toBe(true)
    const shown = help
      .findAll('[data-shortcut-id]')
      .map((node) => node.attributes('data-shortcut-id'))
    expect(shown).toEqual(ACTIVE_SHORTCUTS.map((shortcut) => shortcut.id))

    await press('Escape')
    await flushPromises()
    expect(wrapper.find('[data-testid="keyboard-help"]').exists()).toBe(false)
  })

  it('closes exactly the topmost overlay on Escape', async () => {
    const first = ref(true)
    const second = ref(true)
    const calls: string[] = []
    const Stack = defineComponent({
      setup() {
        useEscapeLayer(first, () => {
          calls.push('first')
          first.value = false
        })
        useEscapeLayer(second, () => {
          calls.push('second')
          second.value = false
        })
        return () => h('div', { 'data-stack': 'true' })
      },
    })
    const wrapper = mount(Stack)
    await nextTick()

    await press('Escape')
    await nextTick()
    expect(calls).toEqual(['second'])
    expect(wrapper.exists()).toBe(true)

    await press('Escape')
    await nextTick()
    expect(calls).toEqual(['second', 'first'])
  })

  it('supports the frozen g sequences', async () => {
    const wrapper = await mountShell()
    await press('g')
    await press('p')
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('plugins')

    await press('g')
    await press('l')
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('logs')

    await press('g')
    await press('d')
    expect(wrapper.find('.orbit-shell').attributes('data-route')).toBe('dashboard')
  })
})

describe('secondary navigation and tabs (CUI-306, NAV-001, UX-004)', () => {
  const items: ViewTabItem[] = [
    { id: 'a', label: 'Alpha' },
    { id: 'b', label: 'Beta', badge: 2 },
    { id: 'c', label: 'Gamma', error: true },
  ]

  it('renders a secondary navigation at three sub-views and tabs below that', () => {
    const vertical = mount(SecondaryNavigation, { props: { items, active: 'a' } })
    expect(vertical.find('.secondary-nav').exists()).toBe(true)
    expect(vertical.find('.view-tabs').exists()).toBe(false)

    const tabs = mount(SecondaryNavigation, {
      props: { items: items.slice(0, 2), active: 'a' },
    })
    expect(tabs.find('.view-tabs').exists()).toBe(true)
    expect(tabs.find('.secondary-nav').exists()).toBe(false)
  })

  it('restores the active tab of a view from its storage key', async () => {
    const first = mount(SecondaryNavigation, {
      props: { items, active: 'a', storageKey: 'plugins-detail' },
    })
    await first.find('[data-tab-id="b"]').trigger('click')
    expect(window.localStorage.getItem('orbit.ui.view.plugins-detail.tab')).toBe('"b"')

    const second = mount(SecondaryNavigation, {
      props: { items, active: 'a', storageKey: 'plugins-detail' },
    })
    await nextTick()
    expect(second.find('[data-tab-id="b"]').classes()).toContain('secondary-nav__item--selected')
  })
})

describe('i18n (I18N-001)', () => {
  it('resolves every navigation, palette and settings label in English', () => {
    for (const section of CORE_SIDEBAR_SECTIONS) {
      expect(translate(section.labelKey).length).toBeGreaterThan(0)
      for (const item of section.items) expect(translate(item.labelKey).length).toBeGreaterThan(0)
    }
    expect(translate(SETTINGS_SIDEBAR_ITEM.labelKey)).toBe('Settings')
    for (const action of PALETTE_ACTIONS)
      expect(translate(action.labelKey).length).toBeGreaterThan(0)
    for (const category of SETTINGS_CATEGORIES) {
      expect(translate(category.labelKey).length).toBeGreaterThan(0)
    }
  })
})

describe('navigation snapshot reconciliation (04-08, DEC-T13, CUI-308)', () => {
  const snapshot = {
    views: [
      {
        view_id: 'hello-world.main',
        plugin_id: 'hello-world',
        label: 'Hello World',
        icon: 'bot',
        route: '/plugins/hello-world/main',
        section: 'default',
        permission: null,
        title: null,
        description: null,
        ui_version: '1.0.0',
      },
    ],
    plugins: { 'hello-world': 'active' as const, archived: 'disabled' as const },
  }

  it('shows plugin pages registered before the client connected', async () => {
    const wrapper = await mountShell({ snapshot })
    const labels = wrapper
      .findAll('[data-nav-section="plugins"] .sidebar-item__label')
      .map((node) => node.text())
    expect(labels).toContain('Hello World')
  })

  it('keeps applying the live events after the hydration', async () => {
    const sink: { push: ((event: NavigationEventPayload) => void) | null } = { push: null }
    const source = {
      subscribe: (handler: (event: NavigationEventPayload) => void) => {
        sink.push = handler
        return () => {}
      },
    }
    const wrapper = await mountShell({ snapshot, source })
    sink.push?.(navEvent('late-plugin', 'page', '/plugins/late-plugin/page', 'Late Page'))
    await nextTick()
    const labels = wrapper
      .findAll('[data-nav-section="plugins"] .sidebar-item__label')
      .map((node) => node.text())
    expect(labels).toContain('Late Page')
    expect(labels).toContain('Hello World')
  })

  it('hydrates the plugin states map (CUI-311 projections)', async () => {
    setActivePinia(createPinia())
    const navigation = useNavigationStore()
    navigation.hydrate(
      snapshot.views.map((view) => ({ ...view, plugin_id: view.plugin_id ?? '' })),
      { archived: 'disabled' },
    )
    expect(navigation.pluginState('archived')).toBe('disabled')
    expect(navigation.pluginState('hello-world')).toBe('active')
  })

  it('leaves the plugins section empty when no snapshot is available', async () => {
    const wrapper = await mountShell({ snapshot: null })
    const labels = wrapper
      .findAll('[data-nav-section="plugins"] .sidebar-item__label')
      .map((node) => node.text())
    expect(labels).toEqual([])
  })
})

describe('direct route to an unresolved plugin view (04-08, CUI-1505, UI 15 §5)', () => {
  it('shows the replacement screen when the plugin is disabled', async () => {
    // A plugin disabled after registration: its route no longer resolves,
    // but a direct request shows the documented replacement screen, not
    // the generic "Page not found".
    const wrapper = await mountShell({
      path: '/plugins/github-connector/repositories',
      events: PLUGIN_EVENTS,
      snapshot: { views: [], plugins: { 'github-connector': 'disabled' } },
    })
    expect(wrapper.find('[data-page="not-found"]').exists()).toBe(false)
    expect(wrapper.find('[data-page="plugin-view-unavailable"]').exists()).toBe(true)
    expect(wrapper.find('.plugin-view-banner').text()).toContain('was deactivated')
  })

  it('keeps the generic not-found outside a known disabled plugin namespace', async () => {
    const wrapper = await mountShell({ path: '/unknown/route' })
    expect(wrapper.find('[data-page="not-found"]').exists()).toBe(true)
    expect(wrapper.find('[data-page="plugin-view-unavailable"]').exists()).toBe(false)
  })
})
