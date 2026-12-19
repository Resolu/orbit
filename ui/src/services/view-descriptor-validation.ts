/**
 * Host-side revalidation of an `orbit.view/1` descriptor (03-06 §1 principle
 * 4: "Double validation" — the Core validates at publication, the Host
 * revalidates before any mount; an invalid view never reaches the DOM).
 *
 * The embedded JSON Schema is the Core-side authority; this module mirrors
 * the structural constraints that matter at render time (closed node types
 * and variants, data-path grammar, i18n-key grammar, size bounds, unique
 * node ids, reference integrity). A dependency-free implementation keeps
 * the Host bundle free of a schema engine while the closed format makes an
 * exhaustive check tractable.
 */
import type {
  ViewBoolSource,
  ViewDescriptor,
  ViewNode,
  ViewTextSource,
  ViewValueSource,
} from '@/types/view-descriptor'

export const VIEW_FORMAT = 'orbit.view/1'
export const VIEW_FORMAT_V2 = 'orbit.view/2'
export const VIEW_FORMATS: readonly string[] = [VIEW_FORMAT, VIEW_FORMAT_V2]

/** Anti-DoS bounds shared by both formats (15-08 §5). */
export const MAX_VIEW_DEPTH = 12
export const MAX_VIEW_NODES = 500
export const MAX_CHART_POINTS = 2000

const NODE_TYPES_V1: ReadonlySet<string> = new Set([
  'Panel',
  'Text',
  'Badge',
  'Status Indicator',
  'Table',
  'Data List',
  'Key Value List',
  'Button',
  'Form Layout',
  'Timeline',
  'Empty State',
  'Error State',
  'Skeleton Loader',
])

const NODE_TYPES_V2: ReadonlySet<string> = new Set([
  ...NODE_TYPES_V1,
  'Chart',
  'Metric Card',
  'Tabs',
  'Columns',
  'Markdown',
])

const CONTROL_VALUES_V1: ReadonlySet<string> = new Set([
  'text',
  'textarea',
  'select',
  'checkbox',
  'toggle',
])

const CONTROL_VALUES_V2: ReadonlySet<string> = new Set([...CONTROL_VALUES_V1, 'number'])

const IDENTIFIER_RE = /^[A-Za-z_][A-Za-z0-9_-]{0,63}$/
const NODE_ID_RE = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/
const DATA_PATH_RE =
  /^[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*|\[(?:0|[1-9][0-9]{0,2})\]){0,7}$/
const I18N_KEY_RE = /^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9-]*){1,5}$/
const INVOCATION_ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const EVENT_RE = /^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*){1,5}$/
const STATE_VALUES: ReadonlySet<string> = new Set([
  'idle',
  'pending',
  'running',
  'paused',
  'completed',
  'failed',
  'cancelled',
  'offline',
  'unknown',
])
const STATE_VALUES_V2: ReadonlySet<string> = new Set([...STATE_VALUES, 'partial'])
const FORBIDDEN_KEYS: ReadonlySet<string> = new Set(['__proto__', 'constructor', 'prototype'])

export interface ViewValidationIssue {
  path: string
  message: string
}

export interface ViewValidationResult {
  valid: boolean
  issues: ViewValidationIssue[]
}

class Issues {
  readonly list: ViewValidationIssue[] = []

  add(path: string, message: string): void {
    if (this.list.length < 50) this.list.push({ path, message })
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function checkValueSource(value: unknown, issues: Issues, path: string): void {
  if (!isRecord(value)) {
    issues.add(path, 'value source must be an object')
    return
  }
  if (value['kind'] === 'literal') {
    if (!('value' in value)) issues.add(path, 'literal requires a value')
    return
  }
  if (value['kind'] === 'binding') {
    checkBinding(value['binding'], issues, path)
    return
  }
  issues.add(path, 'value source kind must be "literal" or "binding"')
}

function checkBinding(binding: unknown, issues: Issues, path: string): void {
  if (!isRecord(binding)) {
    issues.add(path, 'binding must be an object')
    return
  }
  const source = binding['source']
  if (source !== 'state' && source !== 'payload') {
    issues.add(path, 'binding source must be "state" or "payload"')
    return
  }
  const dataPath = binding['path']
  if (typeof dataPath !== 'string' || DATA_PATH_RE.test(dataPath) === false) {
    issues.add(path, `binding path ${String(dataPath)} violates the dataPath grammar`)
  }
  if (source === 'payload' && typeof binding['invocation_id'] !== 'string') {
    issues.add(path, 'a payload binding requires invocation_id')
  }
  if (source === 'state' && binding['invocation_id'] !== undefined) {
    issues.add(path, 'a state binding must not carry invocation_id')
  }
  const fallback = binding['fallback_key']
  if (fallback !== undefined && (typeof fallback !== 'string' || !I18N_KEY_RE.test(fallback))) {
    issues.add(path, 'fallback_key violates the i18n key grammar')
  }
}

function checkBoolSource(value: unknown, issues: Issues, path: string): boolean {
  if (!isRecord(value)) {
    issues.add(path, 'boolean source must be an object')
    return false
  }
  if (value['kind'] === 'literal') {
    if (typeof value['value'] !== 'boolean') issues.add(path, 'literal must be boolean')
    return true
  }
  if (value['kind'] === 'binding') {
    checkBinding(value['binding'], issues, path)
    return true
  }
  issues.add(path, 'boolean source kind must be "literal" or "binding"')
  return false
}

function checkTextSource(value: unknown, issues: Issues, path: string): void {
  if (isRecord(value) && typeof value['key'] === 'string') {
    if (!I18N_KEY_RE.test(value['key'])) {
      issues.add(path, `i18n key ${String(value['key'])} violates the key grammar`)
    }
    const params = value['params']
    if (params !== undefined) {
      if (!isRecord(params)) {
        issues.add(path, 'text params must be an object')
        return
      }
      for (const [name, param] of Object.entries(params)) {
        if (!IDENTIFIER_RE.test(name)) {
          issues.add(`${path}.params.${name}`, 'parameter name violates the identifier grammar')
        } else {
          checkValueSource(param, issues, `${path}.params.${name}`)
        }
      }
    }
    return
  }
  checkBinding(value, issues, path)
}

function checkLocalizedText(value: unknown, issues: Issues, path: string): void {
  if (!isRecord(value) || typeof value['key'] !== 'string') {
    issues.add(path, 'expected a localized text ({key})')
    return
  }
  checkTextSource(value, issues, path)
}

function checkStateValue(
  value: unknown,
  issues: Issues,
  path: string,
  v2: boolean,
): boolean {
  const allowed = v2 ? STATE_VALUES_V2 : STATE_VALUES
  if (!allowed.has(String(value))) {
    issues.add(path, 'state must be a canonical state')
    return false
  }
  return true
}

/** Collect the node ids and reference integrity of the whole tree. */
function checkNode(
  node: unknown,
  issues: Issues,
  path: string,
  seen: Set<string>,
  v2: boolean,
): void {
  if (!isRecord(node)) {
    issues.add(path, 'node must be an object')
    return
  }
  const id = node['id']
  const type = node['type']
  if (typeof id !== 'string' || NODE_ID_RE.test(id) === false) {
    issues.add(`${path}.id`, 'node id violates the nodeId grammar')
    return
  }
  if (seen.has(id)) {
    issues.add(`${path}.id`, `duplicate node id ${id}`)
    return
  }
  seen.add(id)
  const nodeTypes = v2 ? NODE_TYPES_V2 : NODE_TYPES_V1
  if (typeof type !== 'string' || !nodeTypes.has(type)) {
    issues.add(`${path}.type`, `unknown node type ${String(type)}`)
    return
  }
  if (node['when'] !== undefined && !checkBoolSource(node['when'], issues, `${path}.when`)) return

  switch (type) {
    case 'Panel':
      checkChildren(node, issues, path, seen, v2)
      if (node['title'] !== undefined) checkLocalizedText(node['title'], issues, `${path}.title`)
      break
    case 'Text':
      checkTextSource(node['text'], issues, `${path}.text`)
      break
    case 'Badge':
      checkTextSource(node['text'], issues, `${path}.text`)
      if (node['state'] !== undefined) checkStateValue(node['state'], issues, `${path}.state`, v2)
      break
    case 'Status Indicator':
      checkStateValue(node['state'], issues, `${path}.state`, v2)
      if (node['label'] !== undefined) checkTextSource(node['label'], issues, `${path}.label`)
      if (!isRecord(node['a11y']) || typeof node['a11y']['name_key'] !== 'string') {
        issues.add(`${path}.a11y`, 'Status Indicator requires a11y.name_key')
      }
      break
    case 'Table':
      checkTable(node, issues, path)
      break
    case 'Data List':
      checkDataList(node, issues, path)
      break
    case 'Key Value List':
      checkKeyValue(node, issues, path)
      break
    case 'Button':
      checkLocalizedText(node['label'], issues, `${path}.label`)
      if (typeof node['action'] !== 'string' || !IDENTIFIER_RE.test(node['action'])) {
        issues.add(`${path}.action`, 'button action violates the identifier grammar')
      }
      if (!isRecord(node['a11y']) || typeof node['a11y']['name_key'] !== 'string') {
        issues.add(`${path}.a11y`, 'Button requires a11y.name_key')
      }
      if (node['disabled'] !== undefined)
        checkBoolSource(node['disabled'], issues, `${path}.disabled`)
      if (node['loading'] !== undefined) checkBoolSource(node['loading'], issues, `${path}.loading`)
      break
    case 'Form Layout':
      checkFormLayout(node, issues, path, v2)
      break
    case 'Timeline':
      checkTimeline(node, issues, path)
      break
    case 'Empty State':
      checkLocalizedText(node['title'], issues, `${path}.title`)
      checkLocalizedText(node['description'], issues, `${path}.description`)
      if (typeof node['icon'] !== 'string' || !IDENTIFIER_RE.test(node['icon'])) {
        issues.add(`${path}.icon`, 'icon must be an identifier (Lucide dictionary)')
      }
      if (node['action'] !== undefined && !IDENTIFIER_RE.test(String(node['action']))) {
        issues.add(`${path}.action`, 'action violates the identifier grammar')
      }
      break
    case 'Error State':
      checkLocalizedText(node['title'], issues, `${path}.title`)
      checkLocalizedText(node['description'], issues, `${path}.description`)
      if (typeof node['action'] !== 'string' || !IDENTIFIER_RE.test(node['action'])) {
        issues.add(`${path}.action`, 'Error State requires a recovery action')
      }
      break
    case 'Skeleton Loader': {
      const count = node['count']
      if (typeof count !== 'number' || !Number.isInteger(count) || count < 1 || count > 8) {
        issues.add(`${path}.count`, 'count must be an integer between 1 and 8')
      }
      break
    }
    case 'Chart':
      checkChart(node, issues, path, v2)
      break
    case 'Metric Card':
      checkMetricCard(node, issues, path, v2)
      break
    case 'Tabs':
      checkTabs(node, issues, path, seen, v2)
      break
    case 'Columns':
      checkColumns(node, issues, path, seen, v2)
      break
    case 'Markdown':
      checkTextSource(node['text'], issues, `${path}.text`)
      break
    default:
      issues.add(`${path}.type`, `unknown node type ${String(type)}`)
  }
}

function checkChildren(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  seen: Set<string>,
  v2: boolean,
): void {
  const children = node['children']
  if (!Array.isArray(children) || children.length < 1 || children.length > 32) {
    issues.add(`${path}.children`, 'Panel children must contain 1..32 nodes')
    return
  }
  for (const [index, child] of children.entries()) {
    checkNode(child, issues, `${path}.children[${index}]`, seen, v2)
  }
}

function checkTable(node: Record<string, unknown>, issues: Issues, path: string): void {
  const columns = node['columns']
  if (!Array.isArray(columns) || columns.length < 1 || columns.length > 8) {
    issues.add(`${path}.columns`, 'Table columns must contain 1..8 entries')
  } else {
    for (const [index, column] of columns.entries()) {
      if (!isRecord(column) || typeof column['key'] !== 'string') {
        issues.add(`${path}.columns[${index}]`, 'column requires a key')
        continue
      }
      checkLocalizedText(column['label'], issues, `${path}.columns[${index}].label`)
    }
  }
  const rows = node['rows']
  const rowsFrom = node['rows_from']
  if (rows !== undefined && rowsFrom !== undefined) {
    issues.add(`${path}`, 'rows and rows_from are mutually exclusive')
  }
  if (rows === undefined && rowsFrom === undefined) {
    issues.add(`${path}`, 'Table requires rows or rows_from')
  }
  if (rowsFrom !== undefined) checkBinding(rowsFrom, issues, `${path}.rows_from`)
  if (Array.isArray(rows)) {
    if (rows.length > 50) issues.add(`${path}.rows`, 'Table rows are capped at 50')
    for (const [index, row] of rows.entries()) {
      if (!isRecord(row) || !isRecord(row['cells'])) {
        issues.add(`${path}.rows[${index}]`, 'row requires a cells object')
        continue
      }
      for (const [key, cell] of Object.entries(row['cells'])) {
        checkValueSource(cell, issues, `${path}.rows[${index}].cells.${key}`)
      }
    }
  }
}

function checkDataList(node: Record<string, unknown>, issues: Issues, path: string): void {
  const items = node['items']
  const itemsFrom = node['items_from']
  if (items !== undefined && itemsFrom !== undefined) {
    issues.add(`${path}`, 'items and items_from are mutually exclusive')
  }
  if (items === undefined && itemsFrom === undefined) {
    issues.add(`${path}`, 'Data List requires items or items_from')
  }
  if (itemsFrom !== undefined) checkBinding(itemsFrom, issues, `${path}.items_from`)
  if (Array.isArray(items)) {
    if (items.length > 50) issues.add(`${path}.items`, 'Data List items are capped at 50')
    for (const [index, item] of items.entries()) {
      if (!isRecord(item)) {
        issues.add(`${path}.items[${index}]`, 'item must be an object')
        continue
      }
      checkTextSource(item['title'], issues, `${path}.items[${index}].title`)
    }
  }
}

function checkKeyValue(node: Record<string, unknown>, issues: Issues, path: string): void {
  const rows = node['rows']
  if (!Array.isArray(rows) || rows.length < 1 || rows.length > 32) {
    issues.add(`${path}.rows`, 'Key Value List rows must contain 1..32 entries')
    return
  }
  for (const [index, row] of rows.entries()) {
    if (!isRecord(row)) {
      issues.add(`${path}.rows[${index}]`, 'row must be an object')
      continue
    }
    checkLocalizedText(row['label'], issues, `${path}.rows[${index}].label`)
    checkValueSource(row['value'], issues, `${path}.rows[${index}].value`)
  }
}

function checkFormLayout(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  v2: boolean,
): void {
  const fields = node['fields']
  if (!Array.isArray(fields) || fields.length < 1 || fields.length > 24) {
    issues.add(`${path}.fields`, 'Form Layout fields must contain 1..24 entries')
    return
  }
  const controls = v2 ? CONTROL_VALUES_V2 : CONTROL_VALUES_V1
  const keys = new Set<string>()
  for (const [index, field] of fields.entries()) {
    if (!isRecord(field)) {
      issues.add(`${path}.fields[${index}]`, 'field must be an object')
      continue
    }
    const fieldPath = `${path}.fields[${index}]`
    checkLocalizedText(field['label'], issues, `${fieldPath}.label`)
    checkValueSource(field['value'], issues, `${fieldPath}.value`)
    const control = field['control']
    if (typeof control !== 'string' || !controls.has(control)) {
      issues.add(`${fieldPath}.control`, `unknown form control ${String(control)}`)
    }
    if (field['help'] !== undefined) checkLocalizedText(field['help'], issues, `${fieldPath}.help`)
    if (field['options'] !== undefined) {
      const options = field['options']
      if (control !== 'select') {
        issues.add(`${fieldPath}.options`, 'options are only allowed on a select control')
      }
      if (!Array.isArray(options) || options.length < 1 || options.length > 50) {
        issues.add(`${fieldPath}.options`, 'select options must contain 1..50 entries')
      } else {
        for (const [optionIndex, option] of options.entries()) {
          if (!isRecord(option) || typeof option['value'] !== 'string') {
            issues.add(`${fieldPath}.options[${optionIndex}]`, 'option requires a string value')
            continue
          }
          checkLocalizedText(
            option['label'],
            issues,
            `${fieldPath}.options[${optionIndex}].label`,
          )
        }
      }
    } else if (control === 'select') {
      issues.add(`${fieldPath}.options`, 'a select control requires options')
    }
    if (field['rows'] !== undefined) {
      if (control !== 'textarea') {
        issues.add(`${fieldPath}.rows`, 'rows are only allowed on a textarea control')
      } else {
        const rows = field['rows']
        if (typeof rows !== 'number' || !Number.isInteger(rows) || rows < 2 || rows > 12) {
          issues.add(`${fieldPath}.rows`, 'rows must be an integer between 2 and 12')
        }
      }
    }
    if (v2) {
      const key = field['key']
      if (key !== undefined) {
        if (typeof key !== 'string' || !IDENTIFIER_RE.test(key)) {
          issues.add(`${fieldPath}.key`, 'field key violates the identifier grammar')
        } else if (keys.has(key)) {
          issues.add(`${fieldPath}.key`, `duplicate field key ${key}`)
        } else {
          keys.add(key)
        }
      }
      if (field['error_key'] !== undefined) {
        const errorKey = field['error_key']
        if (typeof errorKey !== 'string' || !I18N_KEY_RE.test(errorKey)) {
          issues.add(`${fieldPath}.error_key`, 'error_key violates the i18n key grammar')
        }
      }
    }
  }
  if (!v2) return
  const editable = node['editable']
  if (editable !== undefined && typeof editable !== 'boolean') {
    issues.add(`${path}.editable`, 'editable must be a boolean')
  }
  const submit = node['submit']
  if (editable === true) {
    if (!isRecord(submit)) {
      issues.add(`${path}.submit`, 'an editable form requires submit')
    } else if (typeof submit['action'] !== 'string' || !IDENTIFIER_RE.test(submit['action'])) {
      issues.add(`${path}.submit.action`, 'submit action violates the identifier grammar')
    }
    for (const [index, field] of fields.entries()) {
      if (isRecord(field) && typeof field['key'] !== 'string') {
        issues.add(`${path}.fields[${index}].key`, 'an editable field requires a key')
      }
    }
  } else if (submit !== undefined) {
    issues.add(`${path}.submit`, 'submit is only allowed on an editable form')
  }
  if (isRecord(submit) && submit['confirm'] !== undefined) {
    checkConfirm(submit['confirm'], issues, `${path}.submit.confirm`)
  }
}

function checkConfirm(value: unknown, issues: Issues, path: string): void {
  if (!isRecord(value)) {
    issues.add(path, 'confirm must be an object')
    return
  }
  for (const key of ['title_key', 'message_key', 'confirm_key'] as const) {
    const field = value[key]
    if (typeof field !== 'string' || !I18N_KEY_RE.test(field)) {
      issues.add(`${path}.${key}`, 'confirm keys violate the i18n grammar')
    }
  }
  if (value['danger'] !== undefined && typeof value['danger'] !== 'boolean') {
    issues.add(`${path}.danger`, 'danger must be a boolean')
  }
}

function checkChart(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  v2: boolean,
): void {
  if (!v2) {
    issues.add(`${path}.type`, 'Chart requires orbit.view/2')
    return
  }
  if (!['line', 'bar', 'sparkline'].includes(String(node['variant']))) {
    issues.add(`${path}.variant`, 'chart variant must be line, bar or sparkline')
  }
  const series = node['series']
  if (!Array.isArray(series) || series.length < 1 || series.length > 6) {
    issues.add(`${path}.series`, 'chart series must contain 1..6 entries')
  } else {
    for (const [index, entry] of series.entries()) {
      const seriesPath = `${path}.series[${index}]`
      if (!isRecord(entry)) {
        issues.add(seriesPath, 'series must be an object')
        continue
      }
      checkLocalizedText(entry['label'], issues, `${seriesPath}.label`)
      if (entry['unit'] !== undefined) {
        if (typeof entry['unit'] !== 'string' || entry['unit'].length > 16) {
          issues.add(`${seriesPath}.unit`, 'unit must be a string of at most 16 characters')
        }
      }
      if (entry['state'] !== undefined) {
        checkStateValue(entry['state'], issues, `${seriesPath}.state`, true)
      }
      const points = entry['points']
      if (Array.isArray(points)) {
        if (points.length < 1 || points.length > 200) {
          issues.add(`${seriesPath}.points`, 'series points must contain 1..200 entries')
        }
        for (const [pointIndex, point] of points.entries()) {
          checkValueSource(point, issues, `${seriesPath}.points[${pointIndex}]`)
        }
      } else {
        checkBinding(points, issues, `${seriesPath}.points`)
      }
    }
  }
  const xLabels = node['x_labels']
  if (xLabels !== undefined) {
    if (!Array.isArray(xLabels) || xLabels.length < 1 || xLabels.length > 200) {
      issues.add(`${path}.x_labels`, 'x_labels must contain 1..200 entries')
    } else {
      for (const [index, label] of xLabels.entries()) {
        checkTextSource(label, issues, `${path}.x_labels[${index}]`)
      }
    }
  }
  if (node['threshold'] !== undefined && typeof node['threshold'] !== 'number') {
    issues.add(`${path}.threshold`, 'threshold must be a number')
  }
  const a11y = node['a11y']
  if (!isRecord(a11y) || typeof a11y['name_key'] !== 'string') {
    issues.add(`${path}.a11y`, 'Chart requires a11y.name_key')
  } else {
    if (!I18N_KEY_RE.test(a11y['name_key'])) {
      issues.add(`${path}.a11y.name_key`, 'name_key violates the i18n grammar')
    }
    if (a11y['table_fallback'] !== true) {
      issues.add(`${path}.a11y.table_fallback`, 'Chart requires a11y.table_fallback: true (A11Y-003)')
    }
    if (a11y['description_key'] !== undefined) {
      const description = a11y['description_key']
      if (typeof description !== 'string' || !I18N_KEY_RE.test(description)) {
        issues.add(`${path}.a11y.description_key`, 'description_key violates the i18n grammar')
      }
    }
  }
}

function checkMetricCard(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  v2: boolean,
): void {
  if (!v2) {
    issues.add(`${path}.type`, 'Metric Card requires orbit.view/2')
    return
  }
  checkLocalizedText(node['label'], issues, `${path}.label`)
  checkValueSource(node['value'], issues, `${path}.value`)
  if (node['unit'] !== undefined) {
    if (typeof node['unit'] !== 'string' || node['unit'].length > 16) {
      issues.add(`${path}.unit`, 'unit must be a string of at most 16 characters')
    }
  }
  const delta = node['delta']
  if (delta !== undefined) {
    if (!isRecord(delta)) {
      issues.add(`${path}.delta`, 'delta must be an object')
    } else {
      checkValueSource(delta['value'], issues, `${path}.delta.value`)
      if (!['up', 'down', 'flat'].includes(String(delta['direction']))) {
        issues.add(`${path}.delta.direction`, 'delta direction must be up, down or flat')
      }
    }
  }
  const sparkline = node['sparkline']
  if (sparkline !== undefined) {
    if (!Array.isArray(sparkline) || sparkline.length < 1 || sparkline.length > 60) {
      issues.add(`${path}.sparkline`, 'sparkline must contain 1..60 entries')
    } else {
      for (const [index, point] of sparkline.entries()) {
        checkValueSource(point, issues, `${path}.sparkline[${index}]`)
      }
    }
  }
  if (node['status'] !== undefined) {
    checkStateValue(node['status'], issues, `${path}.status`, true)
  }
  const a11y = node['a11y']
  if (!isRecord(a11y) || typeof a11y['name_key'] !== 'string') {
    issues.add(`${path}.a11y`, 'Metric Card requires a11y.name_key')
  } else if (!I18N_KEY_RE.test(a11y['name_key'])) {
    issues.add(`${path}.a11y.name_key`, 'name_key violates the i18n grammar')
  }
}

function checkTabs(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  seen: Set<string>,
  v2: boolean,
): void {
  if (!v2) {
    issues.add(`${path}.type`, 'Tabs requires orbit.view/2')
    return
  }
  const items = node['items']
  if (!Array.isArray(items) || items.length < 2 || items.length > 8) {
    issues.add(`${path}.items`, 'Tabs items must contain 2..8 entries')
    return
  }
  const ids = new Set<string>()
  for (const [index, item] of items.entries()) {
    const itemPath = `${path}.items[${index}]`
    if (!isRecord(item)) {
      issues.add(itemPath, 'tab must be an object')
      continue
    }
    const id = item['id']
    if (typeof id !== 'string' || !IDENTIFIER_RE.test(id)) {
      issues.add(`${itemPath}.id`, 'tab id violates the identifier grammar')
    } else if (ids.has(id)) {
      issues.add(`${itemPath}.id`, `duplicate tab id ${id}`)
    } else {
      ids.add(id)
    }
    checkLocalizedText(item['label'], issues, `${itemPath}.label`)
    const children = item['children']
    if (!Array.isArray(children) || children.length < 1 || children.length > 16) {
      issues.add(`${itemPath}.children`, 'tab children must contain 1..16 nodes')
      continue
    }
    for (const [childIndex, child] of children.entries()) {
      checkNode(child, issues, `${itemPath}.children[${childIndex}]`, seen, v2)
    }
  }
  const active = node['active']
  if (active !== undefined) {
    if (typeof active !== 'string' || !IDENTIFIER_RE.test(active)) {
      issues.add(`${path}.active`, 'active tab violates the identifier grammar')
    } else if (!ids.has(active)) {
      issues.add(`${path}.active`, `active references unknown tab ${active}`)
    }
  }
}

function checkColumns(
  node: Record<string, unknown>,
  issues: Issues,
  path: string,
  seen: Set<string>,
  v2: boolean,
): void {
  if (!v2) {
    issues.add(`${path}.type`, 'Columns requires orbit.view/2')
    return
  }
  const columns = node['columns']
  if (typeof columns !== 'number' || !Number.isInteger(columns) || columns < 1 || columns > 4) {
    issues.add(`${path}.columns`, 'columns must be an integer between 1 and 4')
  }
  const children = node['children']
  if (!Array.isArray(children) || children.length < 1 || children.length > 8) {
    issues.add(`${path}.children`, 'Columns children must contain 1..8 nodes')
    return
  }
  if (typeof columns === 'number' && children.length < columns) {
    issues.add(`${path}.children`, 'Columns must receive at least one node per declared column')
  }
  for (const [index, child] of children.entries()) {
    checkNode(child, issues, `${path}.children[${index}]`, seen, v2)
  }
}

function checkTimeline(node: Record<string, unknown>, issues: Issues, path: string): void {
  const items = node['items']
  if (!Array.isArray(items) || items.length < 1 || items.length > 12) {
    issues.add(`${path}.items`, 'Timeline items must contain 1..12 entries')
    return
  }
  for (const [index, item] of items.entries()) {
    if (!isRecord(item)) {
      issues.add(`${path}.items[${index}]`, 'item must be an object')
      continue
    }
    checkTextSource(item['label'], issues, `${path}.items[${index}].label`)
  }
}

function checkActions(descriptor: ViewDescriptor, issues: Issues): void {
  const actions = descriptor.actions
  if (actions === undefined) return
  const entries = Object.entries(actions)
  if (entries.length > 16) issues.add('actions', 'at most 16 actions')
  for (const [name, action] of entries) {
    if (!IDENTIFIER_RE.test(name)) {
      issues.add(`actions.${name}`, 'action name violates the identifier grammar')
      continue
    }
    if (action.kind !== 'invoke' && action.kind !== 'ui_service' && action.kind !== 'navigate') {
      issues.add(`actions.${name}`, 'action kind is closed to invoke/ui_service/navigate')
    }
    if (typeof action.invocation_id !== 'string' || !INVOCATION_ID_RE.test(action.invocation_id)) {
      issues.add(`actions.${name}`, 'invocation_id must be a UUID v4')
    }
    if (action.confirm !== undefined) {
      for (const field of ['title_key', 'message_key', 'confirm_key'] as const) {
        const value = action.confirm[field]
        if (typeof value !== 'string' || !I18N_KEY_RE.test(value)) {
          issues.add(`actions.${name}.confirm.${field}`, 'confirm keys violate the i18n grammar')
        }
      }
    }
  }
}

function checkSubscriptions(
  descriptor: ViewDescriptor,
  issues: Issues,
  nodeIds: Set<string>,
): void {
  const subscriptions = descriptor.subscriptions
  if (subscriptions === undefined) return
  const entries = Object.entries(subscriptions)
  if (entries.length > 3) issues.add('subscriptions', 'at most 3 subscriptions')
  for (const [name, subscription] of entries) {
    if (!IDENTIFIER_RE.test(name)) {
      issues.add(`subscriptions.${name}`, 'subscription name violates the identifier grammar')
      continue
    }
    if (typeof subscription.event !== 'string' || !EVENT_RE.test(subscription.event)) {
      issues.add(`subscriptions.${name}`, 'subscription event violates the event grammar')
    }
    if (
      !Array.isArray(subscription.nodes) ||
      subscription.nodes.length < 1 ||
      subscription.nodes.length > 16
    ) {
      issues.add(`subscriptions.${name}`, 'subscription nodes must list 1..16 node ids')
      continue
    }
    for (const target of subscription.nodes) {
      if (!nodeIds.has(target)) {
        issues.add(`subscriptions.${name}`, `subscription targets unknown node ${target}`)
      }
    }
  }
}

/**
 * Anti-DoS bounds shared by both formats (15-08 §5): depth, total node count
 * and the chart point budget. The traversal is iterative with a cycle guard,
 * so a hostile document cannot exhaust the stack.
 */
function checkTreeBounds(root: unknown, issues: Issues): void {
  const stack: Array<{ node: unknown; depth: number }> = [{ node: root, depth: 1 }]
  const visited = new WeakSet<object>()
  let count = 0
  let chartPoints = 0
  while (stack.length > 0) {
    const entry = stack.pop()
    if (entry === undefined) break
    const node = entry.node
    if (!isRecord(node) || visited.has(node)) continue
    visited.add(node)
    count += 1
    if (entry.depth > MAX_VIEW_DEPTH) {
      issues.add('root', `the node tree exceeds the depth bound of ${MAX_VIEW_DEPTH}`)
      return
    }
    if (count > MAX_VIEW_NODES) {
      issues.add('root', `the node tree exceeds the ${MAX_VIEW_NODES}-node bound`)
      return
    }
    if (node['type'] === 'Chart' && Array.isArray(node['series'])) {
      for (const series of node['series']) {
        if (isRecord(series) && Array.isArray(series['points'])) {
          chartPoints += series['points'].length
        }
      }
    }
    if (Array.isArray(node['children'])) {
      for (const child of node['children']) stack.push({ node: child, depth: entry.depth + 1 })
    }
    if (Array.isArray(node['items'])) {
      for (const item of node['items']) {
        if (!isRecord(item) || !Array.isArray(item['children'])) continue
        for (const child of item['children']) {
          stack.push({ node: child, depth: entry.depth + 1 })
        }
      }
    }
  }
  if (chartPoints > MAX_CHART_POINTS) {
    issues.add('root', `the descriptor declares more than ${MAX_CHART_POINTS} chart points`)
  }
}

/**
 * Revalidate a descriptor payload received from the Core. Returns the list
 * of issues; an empty list means the descriptor may be mounted.
 */
export function validateViewDescriptor(payload: unknown): ViewValidationResult {
  const issues = new Issues()
  if (!isRecord(payload)) {
    return { valid: false, issues: [{ path: '', message: 'descriptor must be an object' }] }
  }
  const format = payload['format']
  const v2 = format === VIEW_FORMAT_V2
  if (format !== VIEW_FORMAT && format !== VIEW_FORMAT_V2) {
    issues.add('format', `format must be one of ${VIEW_FORMATS.join(', ')}`)
  }
  const viewId = payload['view_id']
  if (typeof viewId !== 'string' || viewId.length === 0 || viewId.length > 192) {
    issues.add('view_id', 'view_id must be a string of at most 192 characters')
  }
  const revision = payload['revision']
  if (
    typeof revision !== 'number' ||
    !Number.isInteger(revision) ||
    revision < 1 ||
    revision > 2147483647
  ) {
    issues.add('revision', 'revision must be an integer between 1 and 2147483647')
  }
  if (typeof payload['locale'] !== 'string' || !/^[a-z]{2}(-[A-Z]{2})?$/.test(payload['locale'])) {
    issues.add('locale', 'locale must be `aa` or `aa-AA`')
  }
  const state = payload['state']
  if (isRecord(state)) {
    const keys = Object.keys(state)
    if (keys.length > 64) issues.add('state', 'at most 64 state keys')
    for (const key of keys) {
      if (!IDENTIFIER_RE.test(key) || FORBIDDEN_KEYS.has(key)) {
        issues.add(`state.${key}`, 'state key violates the identifier grammar')
      }
    }
  } else {
    issues.add('state', 'state must be an object')
  }
  const payloads = payload['payloads']
  if (payloads !== undefined) {
    if (!isRecord(payloads)) {
      issues.add('payloads', 'payloads must be an object')
    } else if (Object.keys(payloads).length > 16) {
      issues.add('payloads', 'at most 16 payload entries')
    }
  }
  const nodeIds = new Set<string>()
  if (payload['root'] !== undefined) {
    checkTreeBounds(payload['root'], issues)
    checkNode(payload['root'], issues, 'root', nodeIds, v2)
  } else {
    issues.add('root', 'root is required')
  }
  if (payload['actions'] !== undefined || payload['root'] !== undefined) {
    const descriptor = payload as unknown as ViewDescriptor
    checkActions(descriptor, issues)
    // Reference integrity of node-declared actions.
    const actions = descriptor.actions ?? {}
    for (const nodeAction of collectNodeActions(payload['root'])) {
      if (!(nodeAction in actions)) {
        issues.add(`root`, `node references unknown action ${nodeAction}`)
      }
    }
    checkSubscriptions(descriptor, issues, nodeIds)
  }
  return { valid: issues.list.length === 0, issues: issues.list }
}

function collectNodeActions(node: unknown, into: string[] = []): string[] {
  if (!isRecord(node)) return into
  if (typeof node['action'] === 'string') into.push(node['action'])
  // 15-08: an editable form submits through a declared action.
  const submit = node['submit']
  if (isRecord(submit) && typeof submit['action'] === 'string') into.push(submit['action'])
  if (Array.isArray(node['children'])) {
    for (const child of node['children']) collectNodeActions(child, into)
  }
  if (Array.isArray(node['items'])) {
    for (const item of node['items']) {
      if (!isRecord(item)) continue
      if (typeof item['action'] === 'string') into.push(item['action'])
      // Tabs items carry their own children (v2).
      if (Array.isArray(item['children'])) {
        for (const child of item['children']) collectNodeActions(child, into)
      }
    }
  }
  return into
}

/** Convenience guard used by the renderer before mounting. */
export function isRenderableViewDescriptor(payload: unknown): payload is ViewDescriptor {
  return validateViewDescriptor(payload).valid
}

export type { ViewBoolSource, ViewNode, ViewTextSource, ViewValueSource }
