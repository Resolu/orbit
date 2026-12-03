<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import type { TranslationKey } from '@/i18n'
import DashboardPage from '@/components/dashboard/DashboardPage.vue'
import PluginsPage from '@/components/plugins/PluginsPage.vue'
import PluginDetailPage from '@/components/plugins/PluginDetailPage.vue'
import PluginDisabledBanner from '@/components/plugin-view/PluginDisabledBanner.vue'
import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import PluginViewUnavailablePage from '@/components/plugin-view/PluginViewUnavailablePage.vue'
import { iconNameFromName, type IconName } from '@/icons/registry'
import { settingsCategory } from '@/services/settings'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { ResolvedRoute, RouteName } from '@/types/navigation'

import PlaceholderPage from './PlaceholderPage.vue'

const props = defineProps<{ route: ResolvedRoute }>()

const navigation = useNavigationStore()
const router = useRouterStore()

const TITLES: Partial<Record<RouteName, TranslationKey>> = {
  dashboard: 'nav.item.dashboard',
  plugins: 'nav.item.plugins',
  tools: 'nav.item.tools',
  capabilities: 'nav.item.capabilities',
  permissions: 'nav.item.permissions',
  api: 'nav.item.api',
  mcp: 'nav.item.mcp',
  monitoring: 'nav.item.monitoring',
  logs: 'nav.item.logs',
  notifications: 'nav.item.notifications',
  settings: 'nav.item.settings',
}

const ICONS: Partial<Record<RouteName, IconName>> = {
  dashboard: 'dashboard',
  plugins: 'plugins',
  tools: 'tools',
  capabilities: 'capabilities',
  permissions: 'permissions',
  api: 'api',
  mcp: 'mcp',
  monitoring: 'monitoring',
  logs: 'logs',
  notifications: 'notifications',
  settings: 'settings',
}

const page = computed(() => {
  const route = props.route
  if (route.name === 'plugin-view' && route.view) {
    return {
      title: route.view.title || route.view.label,
      icon: iconNameFromName(route.view.icon),
      page: 'plugin-view',
      targetId: route.view.viewId,
      description: translate('page.pluginView.description'),
    }
  }
  if (route.name === 'settings-category') {
    const category = settingsCategory(route.params['category'] ?? '')
    return {
      title: category ? translate(category.labelKey) : (route.params['category'] ?? ''),
      icon: category?.icon ?? 'settings',
      page: 'settings-category',
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  if (route.name === 'plugin-detail') {
    return {
      title: navigation.pluginLabel(route.params['id'] ?? ''),
      icon: 'plugins' as IconName,
      page: route.name,
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  if (route.name === 'tool-detail') {
    return {
      title: route.params['name'] ?? '',
      icon: 'tools' as IconName,
      page: route.name,
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  if (route.name === 'capability-detail') {
    return {
      title: route.params['ref'] ?? '',
      icon: 'capabilities' as IconName,
      page: route.name,
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  if (route.name === 'permission-detail') {
    return {
      title: route.params['grantId'] ?? '',
      icon: 'permissions' as IconName,
      page: route.name,
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  if (route.name === 'api-route') {
    return {
      title: `${route.params['pluginId'] ?? ''} / ${route.params['apiName'] ?? ''}`,
      icon: 'api' as IconName,
      page: route.name,
      targetId: route.name,
      description: translate('page.placeholder.description'),
    }
  }
  return {
    title: translate(TITLES[route.name] ?? 'app.title'),
    icon: ICONS[route.name] ?? 'info',
    page: route.name,
    targetId: route.name,
    description: translate('page.placeholder.description'),
  }
})

function goHome(): void {
  router.navigate('/dashboard')
}

// 04-07 — CUI-1505: a view removed live while the user is on it is replaced
// by the dedicated screen instead of the generic "not found" placeholder.
const removedHere = computed(() => {
  const removed = navigation.lastRemovedView
  if (removed === null) return null
  if (props.route.path !== removed.view.route) return null
  return removed
})

// 04-08 — UI 15 §5: a direct request to an unresolved route of the
// `/plugins/<id>/…` namespace shows the replacement screen when the plugin
// is not active (disabled, uninstalled…) instead of the generic "not found".
// An unknown plugin (never seen by the registry, state defaulting to
// active) or an active plugin with a typo view keeps the generic screen.
const directPluginRoute = computed(() => {
  if (props.route.name !== 'not-found') return null
  const segments = props.route.path.split('/').filter(Boolean)
  if (segments[0] !== 'plugins' || segments.length < 3) return null
  const pluginId = decodeURIComponent(segments[1] ?? '')
  if (pluginId === '' || navigation.pluginState(pluginId) === 'active') return null
  return pluginId
})

function goPlugins(): void {
  router.navigate('/plugins')
}

function goPluginDetail(pluginId: string): void {
  router.navigate(`/plugins/${encodeURIComponent(pluginId)}`)
}
</script>

<template>
  <!-- Generic not-found: unless a plugin view was just removed live on this
       exact path (CUI-1505), or the route falls in the namespace of a
       non-active plugin (04-08, UI 15 §5 replacement screen), both handled
       by their dedicated branches below. -->
  <PlaceholderPage
    v-if="props.route.name === 'not-found' && removedHere === null && directPluginRoute === null"
    :title="translate('page.notFound.title')"
    :description="translate('page.notFound.description')"
    icon-name="search"
    :empty-title="translate('page.notFound.title')"
    :action-label="translate('page.notFound.action')"
    target-id="not-found"
    page="not-found"
    @action="goHome"
  />

  <PlaceholderPage
    v-else-if="props.route.name === 'not-authorized'"
    :title="translate('page.notAuthorized.title')"
    :description="`${translate('page.notAuthorized.description')} ${translate(
      'page.notAuthorized.placeholder',
    )}`"
    icon-name="lock"
    :badge="translate('page.placeholder.badge')"
    :empty-title="translate('page.notAuthorized.title')"
    :action-label="translate('page.notAuthorized.action')"
    target-id="not-authorized"
    page="not-authorized"
    @action="goHome"
  />

  <!-- 04-05: the Dashboard replaces the 04-03 placeholder. -->
  <DashboardPage v-else-if="props.route.name === 'dashboard'" />

  <!-- 04-06: the Plugins pages replace the 04-03 placeholders. -->
  <PluginsPage v-else-if="props.route.name === 'plugins'" />

  <PluginDetailPage
    v-else-if="props.route.name === 'plugin-detail'"
    :plugin-id="props.route.params['id'] ?? ''"
  />

  <!-- 04-07: the plugin view host (orbit.view/1, Shadow DOM, Error Boundary). -->
  <PluginViewHost
    v-else-if="props.route.name === 'plugin-view' && props.route.view"
    :view="props.route.view"
  >
    <template #unavailable="{ pluginLabel, pluginId }">
      <PluginDisabledBanner
        :plugin-label="pluginLabel"
        @go-plugins="goPlugins"
        @go-detail="goPluginDetail(pluginId)"
      />
      <PluginViewUnavailablePage
        :plugin-label="pluginLabel"
        :reason="navigation.pluginState(pluginId) === 'disabled' ? 'disabled' : 'removed'"
        @go-plugins="goPlugins"
        @go-detail="goPluginDetail(pluginId)"
      />
    </template>
  </PluginViewHost>

  <!-- 04-07 — CUI-1505: a view removed live while the user is on it is
       replaced by the dedicated screen instead of the generic placeholder. -->
  <template v-else-if="removedHere !== null">
    <PluginDisabledBanner
      :plugin-label="navigation.pluginLabel(removedHere.view.pluginId)"
      @go-plugins="goPlugins"
      @go-dashboard="goHome"
      @go-detail="goPluginDetail(removedHere.view.pluginId)"
    />
    <PluginViewUnavailablePage
      :plugin-label="navigation.pluginLabel(removedHere.view.pluginId)"
      :reason="
        navigation.pluginState(removedHere.view.pluginId) === 'disabled' ? 'disabled' : 'removed'
      "
      @go-plugins="goPlugins"
      @go-detail="goPluginDetail(removedHere.view.pluginId)"
    />
  </template>

  <template v-else-if="directPluginRoute !== null">
    <PluginDisabledBanner
      :plugin-label="navigation.pluginLabel(directPluginRoute)"
      @go-plugins="goPlugins"
      @go-dashboard="goHome"
      @go-detail="goPluginDetail(directPluginRoute)"
    />
    <PluginViewUnavailablePage
      :plugin-label="navigation.pluginLabel(directPluginRoute)"
      :reason="navigation.pluginState(directPluginRoute) === 'disabled' ? 'disabled' : 'removed'"
      @go-plugins="goPlugins"
      @go-detail="goPluginDetail(directPluginRoute)"
    />
  </template>

  <PlaceholderPage
    v-else
    :title="page.title"
    :description="page.description"
    :icon-name="page.icon"
    :badge="translate('page.placeholder.badge')"
    :target-id="page.targetId"
    :page="page.page"
  />
</template>
