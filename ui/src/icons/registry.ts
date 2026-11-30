/**
 * Lucide-only icon integration (ICON-001) and standard dictionary (ICON-008).
 * No third-party UI component library is used.
 */
import {
  Bell,
  CircleAlert,
  CircleHelp,
  Info,
  ListTodo,
  Maximize2,
  PanelLeft,
  PanelLeftClose,
  RotateCcw,
  Search,
  TriangleAlert,
  WifiOff,
  type LucideIcon,
} from '@lucide/vue'

/** Four standard sizes (ICON-002). */
export const ICON_SIZES = {
  sm: 16,
  md: 20,
  lg: 24,
  xl: 32,
} as const

export type IconSize = keyof typeof ICON_SIZES

/** Same concept -> same icon everywhere; plugins declare extra icons in their manifest. */
export const ICON_REGISTRY = {
  search: Search,
  statusUnknown: CircleHelp,
  statusOffline: WifiOff,
  statusKnown: Info,
  offline: WifiOff,
  startup: Info,
  activity: ListTodo,
  notification: Bell,
  sidebarCollapse: PanelLeftClose,
  sidebarExpand: PanelLeft,
  enlarge: Maximize2,
  error: CircleAlert,
  warning: TriangleAlert,
  retry: RotateCcw,
} as const satisfies Record<string, LucideIcon>

export type IconName = keyof typeof ICON_REGISTRY

/** Resolve a registered icon component by concept. */
export function icon(name: IconName): LucideIcon {
  return ICON_REGISTRY[name]
}
