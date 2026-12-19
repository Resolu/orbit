/** Shared types for the design-system component library (04-02). */

/** The nine canonical functional states (COLOR-STATE-003 — closed list). */
export const FUNCTIONAL_STATES = [
  'idle',
  'pending',
  'running',
  'paused',
  'completed',
  'failed',
  'cancelled',
  'offline',
  'unknown',
] as const

export type FunctionalState = (typeof FUNCTIONAL_STATES)[number]

/** The eight interface states required by UX-006. */
export const INTERFACE_STATES = [
  'loading',
  'empty',
  'error',
  'success',
  'disabled',
  'read-only',
  'partial',
  'offline',
] as const

export type InterfaceState = (typeof INTERFACE_STATES)[number]

export type Density = 'compact' | 'default' | 'comfortable'
export type ControlSize = 'sm' | 'md' | 'lg'
export type FeedbackLevel = 'success' | 'warning' | 'error' | 'info'
export type ButtonVariant = 'primary' | 'secondary' | 'tertiary' | 'ghost' | 'danger'

export interface SelectOption {
  value: string
  label: string
  description?: string
  disabled?: boolean
  group?: string
}

export interface MenuItem {
  id: string
  label: string
  icon?: string
  disabled?: boolean
  danger?: boolean
  separatorBefore?: boolean
}

/** Monitoring vocabulary (CONN-001). */
export type ConnectionState = 'connected' | 'disconnected' | 'reconnecting'

export interface StreamEvent {
  id: string
  type: string
  message?: string
  time: string
}

/** Catalogue data shapes used by table/list components. */
export interface TableColumn {
  key: string
  label: string
  /** primary never hidden; secondary is hidden in compact (TABLE-002). */
  priority?: 'primary' | 'secondary'
  align?: 'left' | 'right'
  mono?: boolean
  sortable?: boolean
  width?: string
}

export interface DataListItem {
  id: string
  title: string
  meta?: string
  icon?: string
}

export interface KeyValueItem {
  label: string
  value: string
  mono?: boolean
  copyable?: boolean
}

export interface TimelineItem {
  id: string
  label: string
  state: FunctionalState
  time?: string
  meta?: string
}

export interface FeedItem {
  id: string
  text: string
  time: string
  source?: string
  link?: string
}

export type LogLevel = 'error' | 'warn' | 'info' | 'debug' | 'trace'

export interface LogLine {
  id?: string
  time: string
  level: LogLevel
  message: string
}

export interface SegmentedOption {
  value: string
  label: string
  disabled?: boolean
}

export interface RadioOption {
  value: string
  label: string
  description?: string
  disabled?: boolean
}

/** One tab of `DsTabs` (navigation.md §4). */
export interface TabItem {
  id: string
  label: string
  disabled?: boolean
  /** An errored tab keeps the `circle-alert` glyph (TAB-003). */
  error?: boolean
  count?: number
}

/** One data series of `DsChart` (15-09 §5.2). */
export interface ChartSeries {
  label: string
  unit?: string
  points: number[]
}
