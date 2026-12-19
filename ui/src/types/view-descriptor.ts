/**
 * Types of the declarative `orbit.view/1` plugin-view descriptor
 * (prompt 03-06, `prompts/reports/view-descriptor-spec.md`).
 *
 * The structure is the CLOSED v1 contract: these types mirror the embedded
 * JSON Schema exactly. Anything outside them is rejected by the Host-side
 * revalidation before any mount (03-06 §1 — a view that is not schema-valid
 * never reaches the DOM).
 */

/** The 13 closed node types of v1 (03-06 §3). */
export type ViewNodeTypeV1 =
  | 'Panel'
  | 'Text'
  | 'Badge'
  | 'Status Indicator'
  | 'Table'
  | 'Data List'
  | 'Key Value List'
  | 'Button'
  | 'Form Layout'
  | 'Timeline'
  | 'Empty State'
  | 'Error State'
  | 'Skeleton Loader'

/** The 5 node types added by `orbit.view/2` (15-08 §2). */
export type ViewNodeTypeV2 = 'Chart' | 'Metric Card' | 'Tabs' | 'Columns' | 'Markdown'

/** All node types served by the Host (v1 + v2). */
export type ViewNodeType = ViewNodeTypeV1 | ViewNodeTypeV2

/** The 9 canonical functional states (COLOR-STATE-003). */
export type ViewState =
  | 'idle'
  | 'pending'
  | 'running'
  | 'paused'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'offline'
  | 'unknown'

/** `stateEnum` of v2 adds the terminal `partial` state (15-08 §3). */
export type ViewStateV2 = ViewState | 'partial'

/** The two descriptor formats served by the Host. */
export type ViewFormat = 'orbit.view/1' | 'orbit.view/2'

/** Grammar-bounded data path: `ident('.' ident | '[' index ']'){0,7}`. */
export interface ViewDataPathBinding {
  source: 'state' | 'payload'
  path: string
  invocation_id?: string
  fallback_key?: string
  format?: 'text' | 'number' | 'integer' | 'boolean' | 'state' | 'iso8601'
}

/** A literal JSON value or a binding (valueSource). */
export type ViewValueSource =
  { kind: 'literal'; value: unknown } | { kind: 'binding'; binding: ViewDataPathBinding }

/** A boolean literal or a binding (boolSource). */
export type ViewBoolSource =
  { kind: 'literal'; value: boolean } | { kind: 'binding'; binding: ViewDataPathBinding }

/** i18n key + optional parameters (localizedText). */
export interface ViewLocalizedText {
  key: string
  params?: Record<string, ViewValueSource>
}

/** Localized text or a direct data binding (textSource). */
export type ViewTextSource = ViewLocalizedText | ViewDataPathBinding

export interface ViewA11y {
  name_key?: string
  description_key?: string
  live?: 'off' | 'polite' | 'assertive'
}

export interface ViewConfirm {
  title_key: string
  message_key: string
  confirm_key: string
  danger?: boolean
}

export interface ViewActionOutcome {
  refresh?: string[]
  error_key?: string
}

/** The three closed action kinds (03-06 §5.1). */
export interface ViewAction {
  kind: 'invoke' | 'ui_service' | 'navigate'
  invocation_id: string
  handler?: string
  service?: 'notify.toast' | 'notify.request' | 'dialogs.confirm'
  route_ref?: string
  args?: Record<string, ViewValueSource>
  confirm?: ViewConfirm
  on?: { success?: ViewActionOutcome; failure?: ViewActionOutcome }
}

export interface ViewSubscription {
  event: string
  nodes: string[]
}

export interface ViewPanelNode {
  id: string
  type: 'Panel'
  variant: 'standard' | 'full-height'
  title?: ViewLocalizedText
  when?: ViewBoolSource
  a11y?: ViewA11y
  children: ViewNode[]
}

export interface ViewTextNode {
  id: string
  type: 'Text'
  variant: 'body-md' | 'body-sm' | 'caption' | 'label' | 'mono-sm' | 'title-md'
  text: ViewTextSource
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewBadgeNode {
  id: string
  type: 'Badge'
  variant: 'neutral' | 'state' | 'accent'
  text: ViewTextSource
  state?: ViewState
  dot?: boolean
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewStatusNode {
  id: string
  type: 'Status Indicator'
  variant: 'dot' | 'dot-label'
  state: ViewState
  label?: ViewTextSource
  when?: ViewBoolSource
  a11y: ViewA11y
}

export interface ViewTableColumn {
  key: string
  label: ViewLocalizedText
  primary: boolean
  mono?: boolean
}

export interface ViewTableRow {
  id: string
  cells: Record<string, ViewValueSource>
}

export interface ViewTableNode {
  id: string
  type: 'Table'
  variant: 'contained' | 'full-height'
  density?: 'compact' | 'default' | 'comfortable'
  columns: ViewTableColumn[]
  rows?: ViewTableRow[]
  rows_from?: ViewDataPathBinding
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewListItem {
  id: string
  title: ViewTextSource
  meta?: ViewTextSource
  state?: ViewState
  action?: string
}

export interface ViewListNode {
  id: string
  type: 'Data List'
  variant: 'on-surface'
  density?: 'compact' | 'default'
  items?: ViewListItem[]
  items_from?: ViewDataPathBinding
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewKeyValueNode {
  id: string
  type: 'Key Value List'
  variant: 'two-column' | 'stacked'
  rows: Array<{
    label: ViewLocalizedText
    value: ViewValueSource
    mono?: boolean
  }>
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewButtonNode {
  id: string
  type: 'Button'
  variant: 'primary' | 'secondary' | 'tertiary' | 'ghost' | 'danger'
  label: ViewLocalizedText
  icon?: string
  action: string
  disabled?: ViewBoolSource
  loading?: ViewBoolSource
  when?: ViewBoolSource
  a11y: ViewA11y
}

export interface ViewFormOption {
  value: string
  label: ViewLocalizedText
}

export interface ViewFormField {
  /** Stable field name; required by an editable form (15-08 §2.6). */
  key?: string
  label: ViewLocalizedText
  control: 'text' | 'textarea' | 'select' | 'checkbox' | 'toggle' | 'number'
  value: ViewValueSource
  required?: boolean
  help?: ViewLocalizedText
  error_key?: string
  options?: ViewFormOption[]
  rows?: number
  mono?: boolean
}

export interface ViewFormSubmit {
  action: string
  confirm?: ViewConfirm
}

export interface ViewFormNode {
  id: string
  type: 'Form Layout'
  variant: 'one-column' | 'two-column'
  fields: ViewFormField[]
  /** Absent/false keeps the read-only v1 rendering (15-08 §2.6). */
  editable?: boolean
  submit?: ViewFormSubmit
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewTimelineNode {
  id: string
  type: 'Timeline'
  orientation: 'vertical' | 'horizontal'
  items: Array<{
    label: ViewTextSource
    at?: ViewValueSource
    state?: ViewState
    description?: ViewTextSource
  }>
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewEmptyStateNode {
  id: string
  type: 'Empty State'
  variant: 'first-use' | 'no-results' | 'empty'
  icon: string
  title: ViewLocalizedText
  description: ViewLocalizedText
  action?: string
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewErrorStateNode {
  id: string
  type: 'Error State'
  title: ViewLocalizedText
  description: ViewLocalizedText
  cause_key?: string
  action: string
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewSkeletonNode {
  id: string
  type: 'Skeleton Loader'
  shape: 'text' | 'circle' | 'row'
  count: number
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewChartSeries {
  label: ViewLocalizedText
  unit?: string
  /** Literal/binding points, or a binding to an array of numbers (15-08 §2.1). */
  points: ViewValueSource[] | ViewDataPathBinding
  state?: ViewStateV2
}

export interface ViewChartA11y {
  name_key: string
  description_key?: string
  /** A11Y-003: the textual table alternative is mandatory. */
  table_fallback: true
}

export interface ViewChartNode {
  id: string
  type: 'Chart'
  variant: 'line' | 'bar' | 'sparkline'
  series: ViewChartSeries[]
  x_labels?: ViewTextSource[]
  threshold?: number
  when?: ViewBoolSource
  a11y: ViewChartA11y
}

export interface ViewMetricDelta {
  value: ViewValueSource
  direction: 'up' | 'down' | 'flat'
}

export interface ViewMetricCardNode {
  id: string
  type: 'Metric Card'
  label: ViewLocalizedText
  value: ViewValueSource
  unit?: string
  delta?: ViewMetricDelta
  sparkline?: ViewValueSource[]
  status?: ViewStateV2
  when?: ViewBoolSource
  a11y: ViewA11y & { name_key: string }
}

export interface ViewTabItem {
  id: string
  label: ViewLocalizedText
  children: ViewNode[]
}

export interface ViewTabsNode {
  id: string
  type: 'Tabs'
  active?: string
  items: ViewTabItem[]
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewColumnsNode {
  id: string
  type: 'Columns'
  columns: number
  children: ViewNode[]
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export interface ViewMarkdownNode {
  id: string
  type: 'Markdown'
  text: ViewTextSource
  when?: ViewBoolSource
  a11y?: ViewA11y
}

export type ViewNodeV1 =
  | ViewPanelNode
  | ViewTextNode
  | ViewBadgeNode
  | ViewStatusNode
  | ViewTableNode
  | ViewListNode
  | ViewKeyValueNode
  | ViewButtonNode
  | ViewFormNode
  | ViewTimelineNode
  | ViewEmptyStateNode
  | ViewErrorStateNode
  | ViewSkeletonNode

export type ViewNodeV2 =
  | ViewChartNode
  | ViewMetricCardNode
  | ViewTabsNode
  | ViewColumnsNode
  | ViewMarkdownNode

/** Every node the Host can render; the format gates which ones are legal. */
export type ViewNode = ViewNodeV1 | ViewNodeV2

/** Root document of `orbit.view/1` or `orbit.view/2` (03-06 §2.1, 15-08 §1). */
export interface ViewDescriptor {
  format: ViewFormat
  view_id: string
  revision: number
  locale: string
  state: Record<string, unknown>
  payloads?: Record<string, unknown>
  root: ViewNode
  subscriptions?: Record<string, ViewSubscription>
  actions?: Record<string, ViewAction>
}
