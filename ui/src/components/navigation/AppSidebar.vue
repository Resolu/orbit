<script setup lang="ts">
import { computed, ref } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES, iconNameFromName, type IconName } from '@/icons/registry'
import { CORE_SIDEBAR_SECTIONS, SETTINGS_SIDEBAR_ITEM } from '@/services/navigation-model'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useViewPermissionsStore } from '@/stores/view-permissions'
import { CORE_VERSION, type SidebarItemDefinition } from '@/types/navigation'

import SidebarItem from './SidebarItem.vue'

const props = withDefaults(defineProps<{ collapsed?: boolean }>(), { collapsed: false })

const navigation = useNavigationStore()
const router = useRouterStore()
const viewPermissions = useViewPermissionsStore()
const navElement = ref<HTMLElement | null>(null)

/** CUI-317/UI-EVOL-03: hide plugin views whose declared permission is not
 *  satisfied for the current principal (Core still revalidates on navigation). */
const pluginGroups = computed(() =>
  navigation.activePluginGroups
    .map((group) => ({
      ...group,
      views: group.views.filter((view) => viewPermissions.isViewVisible(view)),
    }))
    .filter((group) => group.views.length > 0),
)

function itemActive(path: string): boolean {
  const route = router.route
  if (route.name === 'plugin-view') return route.path === path
  return route.navRoot === path
}

function itemIcon(item: SidebarItemDefinition): IconName {
  return item.icon
}

function pluginIcon(view: { icon: string | null }): IconName {
  return iconNameFromName(view.icon)
}

function badgeFor(item: SidebarItemDefinition): number {
  if (item.badge === 'permissions') return navigation.pendingPermissionRequests
  return 0
}

function pluginBadge(pluginId: string): number {
  return navigation.pendingPluginRequests[pluginId] ?? 0
}

function sectionExpanded(sectionId: string): boolean {
  return props.collapsed || !navigation.isSectionCollapsed(sectionId)
}

function goTo(path: string): void {
  router.navigate(path)
}

/** SIDEBAR-003: ArrowRight/Left open and collapse a group. */
function onSectionKeydown(event: KeyboardEvent, sectionId: string): void {
  if (event.key === 'ArrowRight' && navigation.isSectionCollapsed(sectionId)) {
    event.preventDefault()
    navigation.setSectionCollapsed(sectionId, false)
  } else if (event.key === 'ArrowLeft' && !navigation.isSectionCollapsed(sectionId)) {
    event.preventDefault()
    navigation.setSectionCollapsed(sectionId, true)
  }
}

/** A11Y-008: arrow keys move through every visible sidebar control. */
function onNavKeydown(event: KeyboardEvent): void {
  const keys = ['ArrowDown', 'ArrowUp', 'Home', 'End']
  if (!keys.includes(event.key)) return
  const root = navElement.value
  if (!root) return
  const focusables = Array.from(root.querySelectorAll<HTMLElement>('[data-nav-focusable]')).filter(
    (element) => element.closest('[style*="display: none"]') === null,
  )
  if (focusables.length === 0) return
  const current = focusables.indexOf(document.activeElement as HTMLElement)
  let next = current
  if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = focusables.length - 1
  else if (event.key === 'ArrowDown') next = current < 0 ? 0 : (current + 1) % focusables.length
  else next = current <= 0 ? focusables.length - 1 : current - 1
  event.preventDefault()
  focusables[next]?.focus()
}
</script>

<template>
  <!-- SIDEBAR-001/003: 240/56 px, fixed Core order, collapsible persisted groups. -->
  <div ref="navElement" class="app-sidebar" @keydown="onNavKeydown">
    <div class="app-sidebar__brand">
      <component :is="icon('logo')" :size="ICON_SIZES.lg" aria-hidden="true" />
      <span v-if="!props.collapsed" class="app-sidebar__brand-text">
        <span class="app-sidebar__brand-name">{{ translate('app.title') }}</span>
        <span class="app-sidebar__version">
          {{ translate('sidebar.version', { version: CORE_VERSION }) }}
        </span>
      </span>
    </div>

    <div class="app-sidebar__scroll">
      <section
        v-for="section in CORE_SIDEBAR_SECTIONS"
        :key="section.id"
        class="sidebar-section"
        :data-nav-section="section.id"
      >
        <button
          v-if="!props.collapsed"
          class="sidebar-section__header"
          type="button"
          data-nav-focusable
          :aria-expanded="sectionExpanded(section.id)"
          :aria-controls="`sidebar-section-${section.id}`"
          @click="navigation.toggleSection(section.id)"
          @keydown="onSectionKeydown($event, section.id)"
        >
          <component
            :is="icon('chevronDown')"
            :size="ICON_SIZES.sm"
            class="sidebar-section__chevron"
            :class="{ 'sidebar-section__chevron--collapsed': !sectionExpanded(section.id) }"
            aria-hidden="true"
          />
          <span>{{ translate(section.labelKey) }}</span>
        </button>

        <ul
          v-show="sectionExpanded(section.id)"
          :id="`sidebar-section-${section.id}`"
          class="sidebar-section__items"
        >
          <SidebarItem
            v-for="item in section.items"
            :key="item.id"
            :label="translate(item.labelKey)"
            :path="item.path"
            :icon-name="itemIcon(item)"
            :collapsed="props.collapsed"
            :active="itemActive(item.path)"
            :badge="badgeFor(item)"
            @select="goTo"
          />
        </ul>
      </section>

      <!-- CUI-305 / PLUGIN-NAV-002: dynamic PLUGINS section, absent when empty. -->
      <section
        v-if="pluginGroups.length > 0"
        class="sidebar-section sidebar-section--plugins"
        data-nav-section="plugins"
      >
        <div
          v-if="!props.collapsed"
          class="sidebar-section__header sidebar-section__header--static"
        >
          <span>{{ translate('nav.section.plugins') }}</span>
        </div>

        <template v-for="group in pluginGroups" :key="group.pluginId">
          <div
            v-if="group.views.length >= 3"
            class="sidebar-plugin-group"
            :data-plugin-section="group.pluginId"
          >
            <span v-if="!props.collapsed" class="sidebar-plugin-group__label">
              {{ group.label }}
            </span>
            <ul class="sidebar-section__items">
              <SidebarItem
                v-for="view in group.views"
                :key="view.viewId"
                :label="view.label"
                :path="view.route"
                :icon-name="pluginIcon(view)"
                :collapsed="props.collapsed"
                :active="router.route.path === view.route"
                :badge="pluginBadge(group.pluginId)"
                :data-plugin-item="view.viewId"
                @select="goTo"
              />
            </ul>
          </div>

          <ul v-else class="sidebar-section__items" :data-plugin-group="group.pluginId">
            <SidebarItem
              v-for="view in group.views"
              :key="view.viewId"
              :label="view.label"
              :path="view.route"
              :icon-name="pluginIcon(view)"
              :collapsed="props.collapsed"
              :active="router.route.path === view.route"
              :badge="pluginBadge(group.pluginId)"
              :data-plugin-item="view.viewId"
              @select="goTo"
            />
          </ul>
        </template>
      </section>
    </div>

    <!-- SIDEBAR-003: Settings stays at the bottom of the sidebar. -->
    <div class="app-sidebar__footer" data-nav-section="settings">
      <ul class="sidebar-section__items">
        <SidebarItem
          :label="translate(SETTINGS_SIDEBAR_ITEM.labelKey)"
          :path="SETTINGS_SIDEBAR_ITEM.path"
          :icon-name="SETTINGS_SIDEBAR_ITEM.icon"
          :collapsed="props.collapsed"
          :active="itemActive(SETTINGS_SIDEBAR_ITEM.path)"
          @select="goTo"
        />
      </ul>
    </div>
  </div>
</template>

<style scoped>
.app-sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.app-sidebar__brand {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  height: var(--orbit-layout-header-height);
  min-height: var(--orbit-layout-header-height);
  padding-inline: var(--orbit-space-3);
  color: var(--orbit-color-text-primary);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.app-sidebar__brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.app-sidebar__brand-name {
  font-size: var(--orbit-type-body-md-size);
  font-weight: var(--orbit-type-label-weight);
  line-height: var(--orbit-type-body-md-line-height);
}

.app-sidebar__version {
  overflow: hidden;
  font-size: var(--orbit-type-micro-size);
  line-height: var(--orbit-type-micro-line-height);
  color: var(--orbit-color-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-sidebar__scroll {
  flex: 1;
  min-height: 0;
  padding-block: var(--orbit-space-2);
  overflow-y: auto;
}

.sidebar-section {
  margin-top: var(--orbit-space-3);
}

.sidebar-section:first-child {
  margin-top: 0;
}

.sidebar-section__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-1);
  width: calc(100% - var(--orbit-space-4));
  height: var(--orbit-layout-control-md);
  margin-inline: var(--orbit-space-2);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-muted);
  text-align: left;
  background: transparent;
  border: none;
  border-radius: var(--orbit-radius-md);
  cursor: pointer;
}

.sidebar-section__header--static {
  cursor: default;
}

.sidebar-section__header:hover {
  background-color: var(--orbit-color-surface-hover);
}

.sidebar-section__header span {
  overflow: hidden;
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  line-height: var(--orbit-type-label-line-height);
  letter-spacing: var(--orbit-type-label-letter-spacing);
  text-overflow: ellipsis;
  text-transform: uppercase;
  white-space: nowrap;
}

.sidebar-section__chevron {
  flex: none;
  transition: transform var(--orbit-animation-duration-base) var(--orbit-animation-easing-standard);
}

.sidebar-section__chevron--collapsed {
  transform: rotate(-90deg);
}

.sidebar-section__items {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-half);
  margin: 0;
  padding: 0;
}

.sidebar-section--plugins {
  padding-top: var(--orbit-space-2);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}

.sidebar-plugin-group {
  margin-top: var(--orbit-space-2);
}

.sidebar-plugin-group__label {
  display: block;
  overflow: hidden;
  padding: var(--orbit-space-1) var(--orbit-space-4);
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  line-height: var(--orbit-type-label-line-height);
  color: var(--orbit-color-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-sidebar__footer {
  flex: none;
  padding-block: var(--orbit-space-2);
  border-top: var(--orbit-border-width-hairline) solid var(--orbit-color-border-subtle);
}
</style>
