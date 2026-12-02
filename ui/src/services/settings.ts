import type { SettingCategory } from '@/types/navigation'

/** Categories of the Settings page (ui/14 §2); pages arrive in 04-11. */
export const SETTINGS_CATEGORIES: readonly SettingCategory[] = [
  { slug: 'general', labelKey: 'settings.category.general', icon: 'settings' },
  { slug: 'plugins', labelKey: 'settings.category.plugins', icon: 'plugins' },
  { slug: 'system', labelKey: 'settings.category.system', icon: 'server' },
  { slug: 'notifications', labelKey: 'settings.category.notifications', icon: 'notifications' },
  { slug: 'logs', labelKey: 'settings.category.logs', icon: 'logs' },
  { slug: 'monitoring', labelKey: 'settings.category.monitoring', icon: 'monitoring' },
  { slug: 'interface', labelKey: 'settings.category.interface', icon: 'panelRight' },
  { slug: 'storage', labelKey: 'settings.category.storage', icon: 'folderTree' },
]

export function settingsCategory(slug: string): SettingCategory | undefined {
  return SETTINGS_CATEGORIES.find((category) => category.slug === slug)
}
