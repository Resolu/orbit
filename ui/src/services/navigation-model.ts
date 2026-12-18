import type { IconName } from '@/icons/registry'
import type { TranslationKey } from '@/i18n'
import type { SidebarSectionDefinition, ShortcutDefinition } from '@/types/navigation'

/**
 * Fixed Core navigation order (CUI-301/CUI-302). Plugins are appended after
 * these sections and never reorder them. Settings is rendered at the bottom
 * of the sidebar (SIDEBAR-003) but still belongs to the fixed structure.
 */
export const CORE_SIDEBAR_SECTIONS: readonly SidebarSectionDefinition[] = [
  {
    id: 'general',
    labelKey: 'nav.section.general',
    items: [
      { id: 'dashboard', path: '/dashboard', labelKey: 'nav.item.dashboard', icon: 'dashboard' },
    ],
  },
  {
    id: 'ecosystem',
    labelKey: 'nav.section.ecosystem',
    items: [
      { id: 'plugins', path: '/plugins', labelKey: 'nav.item.plugins', icon: 'plugins' },
      { id: 'tools', path: '/tools', labelKey: 'nav.item.tools', icon: 'tools' },
      {
        id: 'capabilities',
        path: '/capabilities',
        labelKey: 'nav.item.capabilities',
        icon: 'capabilities',
      },
    ],
  },
  {
    id: 'access',
    labelKey: 'nav.section.access',
    items: [
      {
        id: 'permissions',
        path: '/permissions',
        labelKey: 'nav.item.permissions',
        icon: 'permissions',
        badge: 'permissions',
      },
      { id: 'api', path: '/api', labelKey: 'nav.item.api', icon: 'api' },
      { id: 'mcp', path: '/mcp', labelKey: 'nav.item.mcp', icon: 'mcp' },
    ],
  },
  {
    id: 'system',
    labelKey: 'nav.section.system',
    items: [
      {
        id: 'monitoring',
        path: '/monitoring',
        labelKey: 'nav.item.monitoring',
        icon: 'monitoring',
      },
      { id: 'logs', path: '/logs', labelKey: 'nav.item.logs', icon: 'logs' },
    ],
  },
]

/** Bottom entry of the sidebar (CUI-301). */
export const SETTINGS_SIDEBAR_ITEM: SidebarSectionDefinition['items'][number] = {
  id: 'settings',
  path: '/settings',
  labelKey: 'nav.item.settings',
  icon: 'settings',
}

export const PLUGIN_SECTION_ID = 'plugins'

export interface PaletteActionDefinition {
  id: string
  labelKey: TranslationKey
  icon: IconName
  commandId: string
  keywords: string
}

/** Global commands indexed in the palette "Actions" group (CUI-307). */
export const PALETTE_ACTIONS: readonly PaletteActionDefinition[] = [
  {
    id: 'action.install-plugin',
    labelKey: 'palette.action.installPlugin',
    icon: 'plus',
    commandId: 'install-plugin',
    keywords: 'install add plugin',
  },
  {
    id: 'action.toggle-plugin',
    labelKey: 'palette.action.togglePlugin',
    icon: 'play',
    commandId: 'toggle-plugin',
    keywords: 'activate deactivate enable disable plugin',
  },
  {
    id: 'action.grant-permission',
    labelKey: 'palette.action.grantPermission',
    icon: 'permissions',
    commandId: 'grant-permission',
    keywords: 'grant permission access authorize',
  },
  {
    id: 'action.mark-notifications-read',
    labelKey: 'palette.action.markNotificationsRead',
    icon: 'notifications',
    commandId: 'mark-notifications-read',
    keywords: 'notifications read inbox',
  },
  {
    id: 'action.export-logs',
    labelKey: 'palette.action.exportLogs',
    icon: 'logs',
    commandId: 'export-logs',
    keywords: 'export download logs',
  },
]

/**
 * Every shortcut actually bound by the shell. The help screen renders this
 * list, so a keyboard action missing here is a defect (KEYB-003).
 * `Cmd/Ctrl+F` is reserved for in-content search (KEYB-001) but no content
 * zone exists in 04-03, so it is intentionally not bound yet.
 */
export const ACTIVE_SHORTCUTS: readonly ShortcutDefinition[] = [
  { id: 'palette', keys: 'mod+k', labelKey: 'shortcut.palette', group: 'global' },
  { id: 'views', keys: 'mod+p', labelKey: 'shortcut.views', group: 'global' },
  { id: 'help', keys: '?', labelKey: 'shortcut.help', group: 'global' },
  { id: 'escape', keys: 'escape', labelKey: 'shortcut.escape', group: 'global' },
  { id: 'sidebar', keys: 'mod+b', labelKey: 'shortcut.sidebar', group: 'navigation' },
  { id: 'dashboard', keys: 'g d', labelKey: 'shortcut.dashboard', group: 'navigation' },
  { id: 'plugins', keys: 'g p', labelKey: 'shortcut.plugins', group: 'navigation' },
  { id: 'logs', keys: 'g l', labelKey: 'shortcut.logs', group: 'navigation' },
  { id: 'notifications', keys: 'g n', labelKey: 'shortcut.notifications', group: 'navigation' },
  { id: 'move', keys: 'up down', labelKey: 'shortcut.move', group: 'lists' },
  { id: 'bounds', keys: 'home end', labelKey: 'shortcut.bounds', group: 'lists' },
  { id: 'switch', keys: 'left right', labelKey: 'shortcut.switch', group: 'lists' },
  { id: 'activate', keys: 'enter', labelKey: 'shortcut.activate', group: 'lists' },
  { id: 'toggle', keys: 'space', labelKey: 'shortcut.toggle', group: 'lists' },
  { id: 'focus', keys: 'tab shift+tab', labelKey: 'shortcut.focus', group: 'lists' },
]
