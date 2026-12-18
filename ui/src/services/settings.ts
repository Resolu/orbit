import type { SettingCategory } from '@/types/navigation'
import type { TranslationKey } from '@/i18n'

/** Categories of the Settings page (ui 14 §2); pages arrive in 04-11. */
export const SETTINGS_CATEGORIES: readonly SettingCategory[] = [
  { slug: 'general', labelKey: 'settings.category.general', icon: 'settings' },
  { slug: 'plugins', labelKey: 'settings.category.plugins', icon: 'plugins' },
  { slug: 'system', labelKey: 'settings.category.system', icon: 'server' },
  { slug: 'connection', labelKey: 'settings.category.connection', icon: 'lock' },
  { slug: 'notifications', labelKey: 'settings.category.notifications', icon: 'notifications' },
  { slug: 'logs', labelKey: 'settings.category.logs', icon: 'logs' },
  { slug: 'monitoring', labelKey: 'settings.category.monitoring', icon: 'monitoring' },
  { slug: 'interface', labelKey: 'settings.category.interface', icon: 'panelRight' },
  { slug: 'storage', labelKey: 'settings.category.storage', icon: 'folderTree' },
  { slug: 'about', labelKey: 'settings.category.about', icon: 'info' },
]

export function settingsCategory(slug: string): SettingCategory | undefined {
  return SETTINGS_CATEGORIES.find((category) => category.slug === slug)
}

/** Secondary-navigation grouping of the settings page (ui 14 §2). */
export interface SettingsNavGroup {
  id: 'core' | 'ui' | 'system' | 'about'
  labelKey: TranslationKey
  categories: readonly string[]
}

export const SETTINGS_NAV_GROUPS: readonly SettingsNavGroup[] = [
  { id: 'core', labelKey: 'settings.group.core', categories: ['general', 'plugins', 'logs', 'storage'] },
  {
    id: 'ui',
    labelKey: 'settings.group.ui',
    categories: ['interface', 'notifications', 'monitoring'],
  },
  { id: 'system', labelKey: 'settings.group.system', categories: ['system', 'connection'] },
  { id: 'about', labelKey: 'settings.group.about', categories: ['about'] },
]
