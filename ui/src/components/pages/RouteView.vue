<script setup lang="ts">
import { computed, watch } from 'vue'

import { translate } from '@/i18n'
import type { TranslationKey } from '@/i18n'
import DashboardPage from '@/components/dashboard/DashboardPage.vue'
import PermissionsPage from '@/components/permissions/PermissionsPage.vue'
import CapabilitiesPage from '@/components/capabilities/CapabilitiesPage.vue'
import LogsPage from '@/components/logs/LogsPage.vue'
import SettingsPage from '@/components/settings/SettingsPage.vue'
import PluginsPage from '@/components/plugins/PluginsPage.vue'
import PluginDetailPage from '@/components/plugins/PluginDetailPage.vue'
import ToolsPage from '@/components/tools/ToolsPage.vue'
import ApiPage from '@/components/api/ApiPage.vue'
import McpPage from '@/components/mcp/McpPage.vue'
import MonitoringPage from '@/components/monitoring/MonitoringPage.vue'
import NotificationsPage from '@/components/notifications/NotificationsPage.vue'
import PluginDisabledBanner from '@/components/plugin-view/PluginDisabledBanner.vue'
import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import PluginViewUnavailablePage from '@/components/plugin-view/PluginViewUnavailablePage.vue'
import { iconNameFromName, type IconName } from '@/icons/registry'
import { settingsCategory } from '@/services/settings'
import { toolRefFromRouteParams } from '@/services/tools'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import type { ResolvedRoute, RouteName } from '@/types/navigation'

import PlaceholderPage from './PlaceholderPage.vue'

const props = defineProps<{ route: ResolvedRoute }>()

const navigation = useNavigationStore()
const router = useRouterStore()
const viewPermissions = useViewPermissionsStore()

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

// UI-EVOL-03 — the permission of the plugin view currently displayed is
// evaluated Core-side as soon as it is known (direct URL included); while
// the answer is unknown the entry stays visible (CUI-318 fallback) and the
// Core still revalidates at every navigation (CUI-1701).
const currentViewPermission = computed<string | null>(() =>
  props.route.name === 'plugin-view' && props.route.view ? props.route.view.permission : null,
)

watch(
  currentViewPermission,
  (permission) => {
    if (permission !== null) void viewPermissions.evaluatePermission(permission)
  },
  { immediate: true },
)

/** CUI-1702: a direct request to a plugin view whose permission is
 * evaluated as not satisfied shows the dedicated screen — without
 * disclosing the protected target. */
const pluginViewDenied = computed(
  () =>
    props.route.name === 'plugin-view' &&
    props.route.view !== undefined &&
    props.route.view.permission !== null &&
    !viewPermissions.isPermissionSatisfied(props.route.view.permission),
)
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

  <!-- 05-04: the /permissions page replaces the 04-03 placeholder. -->
  <PermissionsPage v-else-if="props.route.name === 'permissions'" />

  <!-- 06-03: the /tools page (catalogue + Accès par plugin) and the
       CUI-312 deep-linkable detail route (the panel opens over the
       catalogue with the route-resolved reference). -->
  <ToolsPage
    v-else-if="props.route.name === 'tools'"
    :initial-ref="null"
  />
  <ToolsPage
    v-else-if="props.route.name === 'tool-detail'"
    :initial-ref="toolRefFromRouteParams(props.route.params['provider'] ?? '', props.route.params['name'] ?? '')"
  />

  <!-- 07-03: the /api page and the CUI-312 deep-linkable route detail. -->
  <ApiPage v-else-if="props.route.name === 'api'" />
  <ApiPage
    v-else-if="props.route.name === 'api-route'"
    :initial-route="{
      pluginId: props.route.params['pluginId'] ?? '',
      apiName: props.route.params['apiName'] ?? '',
      version: props.route.params['version'] ?? '',
    }"
  />

  <!-- 08-03: the /mcp page (exposure, external servers, clients, errors). -->
  <McpPage v-else-if="props.route.name === 'mcp'" />

  <!-- 09-03: the /notifications history page. -->
  <NotificationsPage v-else-if="props.route.name === 'notifications'" />

  <!-- 10-02: the /monitoring supervision page (health, incidents, plugins). -->
  <MonitoringPage v-else-if="props.route.name === 'monitoring'" />

  <!-- 04-09: the /capabilities page (read-only catalogue). -->
  <CapabilitiesPage
    v-else-if="props.route.name === 'capabilities' || props.route.name === 'capability-detail'"
    :initial-ref="props.route.name === 'capability-detail' ? (props.route.params['ref'] ?? null) : null"
  />

  <!-- 04-10: the /logs page (diagnostic, read-only). -->
  <LogsPage v-else-if="props.route.name === 'logs'" />

  <!-- 04-11: the /settings page (Core configuration + UI preferences). -->
  <SettingsPage v-else-if="props.route.name === 'settings'" category="general" />
  <SettingsPage
    v-else-if="props.route.name === 'settings-category'"
    :category="props.route.params['category'] ?? 'general'"
  />

  <!-- UI-EVOL-03/CUI-1702: direct URL to a plugin view whose permission is
       not satisfied — dedicated screen, no disclosure of the target. -->
  <PlaceholderPage
    v-else-if="pluginViewDenied"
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
