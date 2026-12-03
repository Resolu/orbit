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
export type ViewNodeType =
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

export interface ViewFormField {
  label: ViewLocalizedText
  control: 'text' | 'textarea' | 'select' | 'checkbox' | 'toggle'
  value: ViewValueSource
  help?: ViewLocalizedText
  mono?: boolean
}

export interface ViewFormNode {
  id: string
  type: 'Form Layout'
  variant: 'one-column' | 'two-column'
  fields: ViewFormField[]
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

export type ViewNode =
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

/** Root document of the `orbit.view/1` format (03-06 §2.1). */
export interface ViewDescriptor {
  format: 'orbit.view/1'
  view_id: string
  revision: number
  locale: string
  state: Record<string, unknown>
  payloads?: Record<string, unknown>
  root: ViewNode
  subscriptions?: Record<string, ViewSubscription>
  actions?: Record<string, ViewAction>
}
