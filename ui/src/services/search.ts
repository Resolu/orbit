/**
 * Command-palette index (CUI-307/308, SEARCH-002).
 *
 * The index is a pure projection of the navigation registry plus the finite
 * Core catalogues. It is rebuilt by Vue whenever a plugin view enters or
 * leaves, which is exactly the CUI-308 requirement — no polling. Permission
 * filtering (CUI-309) is represented by the optional `isVisible` predicate:
 * it is inactive until the permissions phase provides an evaluator.
 */
import { translate } from '@/i18n'
import { iconNameFromName, type IconName } from '@/icons/registry'
import { PALETTE_ACTIONS } from '@/services/navigation-model'
import { NATIVE_ROOT_ROUTES } from '@/services/router'
import { SETTINGS_CATEGORIES } from '@/services/settings'
import type {
  PaletteMode,
  PluginGroup,
  SearchGroup,
  SearchGroupId,
  SearchItem,
} from '@/types/navigation'

export const MAX_RESULTS_PER_GROUP = 5

export const SEARCH_GROUP_ORDER: readonly SearchGroupId[] = [
  'views',
  'actions',
  'objects',
  'ecosystem',
  'settings',
]

export interface BuildSearchIndexInput {
  pluginGroups: readonly PluginGroup[]
  /** CUI-310 extension point: plugin-declared business objects. */
  ecosystemItems?: readonly SearchItem[]
  /** CUI-309: hide entries not permitted for the current principal (UI-EVOL-03). */
  isVisible?: (item: SearchItem) => boolean
}

function normalize(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()
}

function editDistanceAtMostOne(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1) return false
  let indexA = 0
  let indexB = 0
  let differences = 0
  while (indexA < a.length && indexB < b.length) {
    if (a[indexA] === b[indexB]) {
      indexA += 1
      indexB += 1
      continue
    }
    differences += 1
    if (differences > 1) return false
    if (a.length > b.length) indexA += 1
    else if (b.length > a.length) indexB += 1
    else {
      indexA += 1
      indexB += 1
    }
  }
  return differences + (a.length - indexA) + (b.length - indexB) <= 1
}

function subsequenceScore(query: string, text: string): number {
  let index = 0
  let gaps = 0
  let previous = -1
  for (const character of query) {
    const found = text.indexOf(character, index)
    if (found < 0) return 0
    if (previous >= 0) gaps += found - previous - 1
    previous = found
    index = found + character.length
  }
  return Math.max(120, 300 - gaps * 4)
}

/**
 * Scored fuzzy match: exact > prefix > word prefix > substring > typo >
 * subsequence (SEARCH-002). Zero means "no match".
 */
export function fuzzyScore(query: string, candidate: string): number {
  const needle = normalize(query)
  const haystack = normalize(candidate)
  if (needle.length === 0) return 1
  if (haystack.length === 0) return 0
  if (haystack === needle) return 1000 + needle.length
  if (haystack.startsWith(needle)) return 800 - (haystack.length - needle.length)
  const words = haystack.split(/[^a-z0-9]+/).filter(Boolean)
  if (words.some((word) => word.startsWith(needle))) return 700
  const position = haystack.indexOf(needle)
  if (position >= 0) return 600 - position
  if (needle.length >= 3 && words.some((word) => editDistanceAtMostOne(needle, word))) {
    return 320
  }
  return subsequenceScore(needle, haystack)
}

function itemScore(query: string, item: SearchItem): number {
  return Math.max(
    fuzzyScore(query, item.label),
    Math.round(fuzzyScore(query, item.keywords) * 0.85),
    Math.round(fuzzyScore(query, item.pathLabel) * 0.5),
  )
}

const VIEW_SHORTCUTS: Readonly<Record<string, string>> = {
  dashboard: 'g d',
  plugins: 'g p',
  logs: 'g l',
}

function nativeViewItems(): SearchItem[] {
  return NATIVE_ROOT_ROUTES.map((route) => ({
    id: `view:${route.name}`,
    group: 'views',
    label: translate(route.labelKey),
    icon: route.icon,
    pathLabel: translate('palette.path.navigation'),
    keywords: `${route.name} ${translate(route.labelKey)}`,
    targetId: route.name,
    path: route.pattern,
    ...(VIEW_SHORTCUTS[route.name] ? { shortcut: VIEW_SHORTCUTS[route.name] } : {}),
  }))
}

function pluginViewItems(groups: readonly PluginGroup[]): SearchItem[] {
  return groups.flatMap((group) =>
    group.views.map((view) => {
      const disabled = group.state === 'disabled'
      return {
        id: `view:${view.viewId}`,
        group: 'views' as const,
        label: view.label,
        icon: iconNameFromName(view.icon),
        pathLabel: `${translate('nav.section.plugins')} / ${group.label}`,
        keywords: `${view.viewId} ${view.label} ${group.label} ${view.title ?? ''}`,
        targetId: view.viewId,
        path: view.route,
        permission: view.permission,
        ...(disabled
          ? {
              disabled: true,
              disabledReason: translate('palette.disabled'),
              replacementAction: 'activate-plugin' as const,
              pluginId: group.pluginId,
            }
          : {}),
      }
    }),
  )
}

function actionItems(): SearchItem[] {
  return PALETTE_ACTIONS.map((action) => ({
    id: action.id,
    group: 'actions',
    label: translate(action.labelKey),
    icon: action.icon,
    pathLabel: translate('palette.group.actions'),
    keywords: action.keywords,
    targetId: action.id,
    commandId: action.commandId,
  }))
}

function objectItems(groups: readonly PluginGroup[]): SearchItem[] {
  return groups.map((group) => {
    const views = String(group.views.length)
    return {
      id: `object:${group.pluginId}`,
      group: 'objects' as const,
      label: group.label,
      icon: 'plugins' as IconName,
      pathLabel: translate('palette.group.objects'),
      keywords: `${group.pluginId} plugin ${group.label}`,
      targetId: `plugin:${group.pluginId}`,
      subtitle: `${translate(
        group.state === 'active' ? 'palette.plugin.active' : 'palette.plugin.disabled',
      )} · ${translate('palette.plugin.views', { count: views })}`,
      path: `/plugins/${group.pluginId}`,
    }
  })
}

function settingsItems(): SearchItem[] {
  return SETTINGS_CATEGORIES.map((category) => ({
    id: `settings:${category.slug}`,
    group: 'settings' as const,
    label: translate(category.labelKey),
    icon: category.icon,
    pathLabel: translate('nav.item.settings'),
    keywords: `${category.slug} settings ${translate(category.labelKey)}`,
    targetId: `settings:${category.slug}`,
    path: `/settings/${category.slug}`,
  }))
}

/** Build the full, ordered five-group index from current navigation state. */
export function buildSearchIndex(input: BuildSearchIndexInput): SearchGroup[] {
  const visible = input.isVisible ?? (() => true)
  const definitions: Array<{
    id: SearchGroupId
    labelKey: SearchGroup['labelKey']
    items: SearchItem[]
  }> = [
    {
      id: 'views',
      labelKey: 'palette.group.views',
      items: [...nativeViewItems(), ...pluginViewItems(input.pluginGroups)],
    },
    { id: 'actions', labelKey: 'palette.group.actions', items: actionItems() },
    { id: 'objects', labelKey: 'palette.group.objects', items: objectItems(input.pluginGroups) },
    {
      id: 'ecosystem',
      labelKey: 'palette.group.ecosystem',
      items: [...(input.ecosystemItems ?? [])],
    },
    { id: 'settings', labelKey: 'palette.group.settings', items: settingsItems() },
  ]

  return definitions.map((definition) => {
    const items = definition.items.filter(visible)
    return {
      id: definition.id,
      labelKey: definition.labelKey,
      items,
      total: items.length,
    }
  })
}

/**
 * Filter and score an index for the current query. `views` mode is the
 * `Cmd/Ctrl+P` entry point (views/files only); every other mode shows all
 * groups. Empty groups are omitted and each group is capped at 5.
 */
export function searchGroups(
  groups: readonly SearchGroup[],
  query: string,
  mode: PaletteMode = 'all',
): SearchGroup[] {
  const trimmed = query.trim()
  const result: SearchGroup[] = []
  for (const group of groups) {
    if (mode === 'views' && group.id !== 'views') continue
    const matches =
      trimmed.length === 0
        ? group.items
        : group.items
            .map((item) => ({ item, score: itemScore(trimmed, item) }))
            .filter((entry) => entry.score > 0)
            .sort(
              (left, right) =>
                right.score - left.score || left.item.label.localeCompare(right.item.label),
            )
            .map((entry) => entry.item)
    if (matches.length === 0) continue
    result.push({
      ...group,
      items: matches.slice(0, MAX_RESULTS_PER_GROUP),
      total: matches.length,
    })
  }
  return result
}

/** Flatten groups in visual order for roving keyboard selection (SEARCH-003). */
export function flattenResults(groups: readonly SearchGroup[]): SearchItem[] {
  return groups.flatMap((group) => group.items)
}
