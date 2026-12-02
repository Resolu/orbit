<script setup lang="ts">
import { computed } from 'vue'

import { translate } from '@/i18n'
import type { TranslationKey } from '@/i18n'
import DashboardPage from '@/components/dashboard/DashboardPage.vue'
import PluginsPage from '@/components/plugins/PluginsPage.vue'
import PluginDetailPage from '@/components/plugins/PluginDetailPage.vue'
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
</script>

<template>
  <PlaceholderPage
    v-if="props.route.name === 'not-found'"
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
