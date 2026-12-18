import { TOKENS } from '@/tokens/generated'

import type { Density } from './types'

function px(value: string): number {
  return Number.parseInt(value, 10)
}

/** Section 9 layout tokens exposed to virtualisation math (DATA-001). */
export const DENSITY_ROW_HEIGHTS: Record<Density, number> = {
  compact: px(TOKENS['layout.row.compact']),
  default: px(TOKENS['layout.row.default']),
  comfortable: px(TOKENS['layout.row.comfortable']),
}

export const CONTROL_HEIGHTS: Record<'sm' | 'md' | 'lg', number> = {
  sm: px(TOKENS['layout.control.sm']),
  md: px(TOKENS['layout.control.md']),
  lg: px(TOKENS['layout.control.lg']),
}

export const PANEL_WIDTHS = {
  min: px(TOKENS['layout.panel.min']),
  default: px(TOKENS['layout.panel.default']),
  wide: px(TOKENS['layout.panel.wide']),
} as const
