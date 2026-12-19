<script setup lang="ts">
/**
 * Mapping of the 13 closed node types of `orbit.view/1` (03-06 §3) onto the
 * Core component catalogue. The renderer owns no logic: every string, value
 * and boolean comes from the render context (bindings + plugin i18n), and a
 * confined resolution failure replaces only the zone of the node — never
 * the raw key, never a crash of the view (I18N-001, CUI-1508).
 */
import { computed, ref, watch } from 'vue'

import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsChart from '@/components/ds/data/DsChart.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsMarkdown from '@/components/ds/data/DsMarkdown.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTimeline from '@/components/ds/data/DsTimeline.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsMetricCard from '@/components/ds/cards/DsMetricCard.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsTabs from '@/components/ds/navigation/DsTabs.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import DsDataList from '@/components/ds/tables/DsDataList.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import type {
  ChartSeries,
  DataListItem,
  FunctionalState,
  KeyValueItem,
  TabItem,
  TableColumn,
  TimelineItem,
} from '@/components/ds/types'
import { useCompactViewport } from '@/composables/useCompactViewport'
import { icon, iconNameFromName } from '@/icons/registry'
import EditableFormLayout from './EditableFormLayout.vue'
import { useViewRenderContext } from './view-render-context'
import type {
  ViewDataPathBinding,
  ViewFormNode,
  ViewNode,
  ViewStateV2,
  ViewTabItem,
  ViewValueSource,
} from '@/types/view-descriptor'

const props = defineProps<{ node: ViewNode }>()

const context = useViewRenderContext()
const compactViewport = useCompactViewport()

/**
 * Map the descriptor state onto the closed functional states of the DS.
 * `partial` (v2) has no canonical functional state or token yet: it is
 * rendered as `pending` (incomplete) and the Metric Card keeps the exact
 * `partial` status with a warning dot. Reported as a DS gap.
 */
function boundState(value: ViewStateV2 | undefined): FunctionalState {
  if (value === 'partial') return 'pending'
  return (value ?? 'unknown') as FunctionalState
}

/** A `textSource` resolved for display; `null` = confined render error. */
function displayText(text: Parameters<typeof context.resolveText>[0]): string | null {
  const resolved = context.resolveText(text)
  return resolved.ok ? resolved.text : null
}

function nodeVisible(node: ViewNode): boolean {
  return node.when === undefined || context.resolveBool(node.when)
}

const isVisible = computed(() => nodeVisible(props.node))

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  return String(value)
}

// -- per-type projections (conditional props keep exactOptionalPropertyTypes) ---

const panel = computed(() => {
  if (props.node.type !== 'Panel') return null
  const title = props.node.title === undefined ? null : displayText(props.node.title)
  return {
    visible: nodeVisible(props.node),
    children: props.node.children,
    titleFailed: props.node.title !== undefined && title === null,
    live: props.node.a11y?.live ?? null,
    props: { ...(title !== null ? { title } : {}) },
  }
})

const text = computed(() => {
  if (props.node.type !== 'Text') return null
  return {
    visible: nodeVisible(props.node),
    value: displayText(props.node.text),
    variant: props.node.variant,
    live: props.node.a11y?.live ?? null,
  }
})

/** Descriptor Badge variants map onto the DsBadge variants (closed v1). */
const BADGE_VARIANTS: Record<'neutral' | 'state' | 'accent', 'neutral' | 'status' | 'accent'> = {
  neutral: 'neutral',
  state: 'status',
  accent: 'accent',
}

const badge = computed(() => {
  if (props.node.type !== 'Badge') return null
  const value = displayText(props.node.text)
  const state = props.node.variant === 'state' ? boundState(props.node.state) : undefined
  return {
    visible: nodeVisible(props.node),
    value,
    variant: BADGE_VARIANTS[props.node.variant],
    live: props.node.a11y?.live ?? null,
    props: { ...(state !== undefined ? { state } : {}) },
  }
})

const status = computed(() => {
  if (props.node.type !== 'Status Indicator') return null
  const label = props.node.label === undefined ? null : displayText(props.node.label)
  const name =
    props.node.a11y.name_key === undefined ? null : displayText({ key: props.node.a11y.name_key })
  return {
    visible: nodeVisible(props.node),
    state: boundState(props.node.state),
    compact: props.node.variant === 'dot',
    live: props.node.a11y?.live ?? null,
    props: {
      ...(label !== null ? { label } : {}),
      ...(name !== null ? { object: name } : {}),
    },
  }
})

const table = computed(() => {
  if (props.node.type !== 'Table') return null
  const columns: TableColumn[] = props.node.columns.map((column) => ({
    key: column.key,
    label: displayText(column.label) ?? '',
    priority: column.primary ? 'primary' : 'secondary',
    ...(column.mono === true ? { mono: true } : {}),
  }))
  const rows: Array<Record<string, unknown>> = []
  if (props.node.rows !== undefined) {
    for (const row of props.node.rows) {
      const cells: Record<string, unknown> = {}
      for (const [key, source] of Object.entries(row.cells)) {
        cells[key] = context.resolveValue(source)
      }
      rows.push(cells)
    }
  } else if (props.node.rows_from !== undefined) {
    const bound = context.resolveValue({ kind: 'binding', binding: props.node.rows_from })
    if (Array.isArray(bound)) {
      for (const entry of bound) {
        if (typeof entry === 'object' && entry !== null) rows.push({ ...(entry as object) })
      }
    }
  }
  return {
    visible: nodeVisible(props.node),
    label:
      props.node.a11y?.name_key === undefined
        ? props.node.id
        : (displayText({ key: props.node.a11y.name_key }) ?? props.node.id),
    columns,
    rows,
    density: props.node.density ?? 'default',
  }
})

const dataList = computed(() => {
  if (props.node.type !== 'Data List') return null
  const items: DataListItem[] = []
  if (props.node.items !== undefined) {
    for (const item of props.node.items) {
      items.push({
        id: item.id,
        title: displayText(item.title) ?? '',
        ...(item.meta === undefined ? {} : { meta: displayText(item.meta) ?? '' }),
      })
    }
  } else if (props.node.items_from !== undefined) {
    const bound = context.resolveValue({ kind: 'binding', binding: props.node.items_from })
    if (Array.isArray(bound)) {
      let index = 0
      for (const entry of bound) {
        if (typeof entry === 'object' && entry !== null) {
          const record = entry as Record<string, unknown>
          items.push({
            id: typeof record['id'] === 'string' ? record['id'] : `item-${String(index)}`,
            title: typeof record['title'] === 'string' ? record['title'] : `item-${String(index)}`,
            ...(typeof record['meta'] === 'string' ? { meta: record['meta'] } : {}),
          })
        }
        index += 1
      }
    }
  }
  return {
    visible: nodeVisible(props.node),
    label:
      props.node.a11y?.name_key === undefined
        ? props.node.id
        : (displayText({ key: props.node.a11y.name_key }) ?? props.node.id),
    items,
    density: props.node.density ?? 'default',
  }
})

const keyValue = computed(() => {
  if (props.node.type !== 'Key Value List') return null
  const items: KeyValueItem[] = props.node.rows.map((row) => ({
    label: displayText(row.label) ?? '',
    value: formatValue(context.resolveValue(row.value)),
    ...(row.mono === true ? { mono: true } : {}),
  }))
  return {
    visible: nodeVisible(props.node),
    items,
    live: props.node.a11y?.live ?? null,
  }
})

const button = computed(() => {
  if (props.node.type !== 'Button') return null
  const action = props.node.action
  const running = action !== undefined && action !== null && context.isActionRunning(action)
  return {
    visible: nodeVisible(props.node),
    label: displayText(props.node.label),
    variant: props.node.variant === 'ghost' ? 'tertiary' : props.node.variant,
    disabled:
      running ||
      (props.node.disabled === undefined ? false : context.resolveBool(props.node.disabled)),
    loading:
      running ||
      (props.node.loading === undefined ? false : context.resolveBool(props.node.loading)),
    icon: props.node.icon === undefined ? null : iconNameFromName(props.node.icon),
    name:
      props.node.a11y?.name_key === undefined
        ? null
        : displayText({ key: props.node.a11y.name_key }),
    action: props.node.action,
  }
})

const form = computed(() => {
  if (props.node.type !== 'Form Layout') return null
  return {
    visible: nodeVisible(props.node),
    twoColumn: props.node.variant === 'two-column',
    fields: props.node.fields.map((field) => ({
      label: displayText(field.label) ?? '',
      value: formatValue(context.resolveValue(field.value)),
      help: field.help === undefined ? null : displayText(field.help),
      mono: field.mono === true,
    })),
  }
})

const timeline = computed(() => {
  if (props.node.type !== 'Timeline') return null
  const items: TimelineItem[] = props.node.items.map((item, index) => ({
    id: `timeline-${String(index)}`,
    label: displayText(item.label) ?? '',
    state: boundState(item.state),
    ...(item.at === undefined ? {} : { time: formatValue(context.resolveValue(item.at)) }),
  }))
  return {
    visible: nodeVisible(props.node),
    items,
    orientation: props.node.orientation,
  }
})

const emptyState = computed(() => {
  if (props.node.type !== 'Empty State') return null
  const title = displayText(props.node.title)
  const description = displayText(props.node.description)
  return {
    visible: nodeVisible(props.node),
    icon: iconNameFromName(props.node.icon),
    title,
    hasAction: props.node.action !== undefined,
    action: props.node.action,
    props: {
      ...(description !== null ? { description } : {}),
      ...(props.node.action !== undefined && title !== null ? { actionLabel: title } : {}),
    },
  }
})

const errorState = computed(() => {
  if (props.node.type !== 'Error State') return null
  const title = displayText(props.node.title)
  const description = displayText(props.node.description)
  return {
    visible: nodeVisible(props.node),
    title,
    action: props.node.action,
    props: { ...(description !== null ? { description } : {}) },
  }
})

const skeleton = computed(() => {
  if (props.node.type !== 'Skeleton Loader') return null
  return {
    visible: nodeVisible(props.node),
    shape: props.node.shape,
    count: Math.max(1, Math.min(props.node.count, 16)),
  }
})

// ------------------------------------------------- orbit.view/2 nodes ---

const INVALID = Symbol('invalid')

/** Resolve a chart series to finite numbers; anything else invalidates the node. */
function resolvePoints(
  points: ViewValueSource[] | ViewDataPathBinding,
): number[] | typeof INVALID {
  let raw: unknown[]
  if (Array.isArray(points)) {
    raw = points.map((point) => context.resolveValue(point))
  } else {
    const bound = context.resolveValue({ kind: 'binding', binding: points })
    if (!Array.isArray(bound)) return INVALID
    raw = bound
  }
  const numbers: number[] = []
  for (const value of raw) {
    if (typeof value !== 'number' || !Number.isFinite(value)) return INVALID
    numbers.push(value)
  }
  return numbers
}

const chart = computed(() => {
  if (props.node.type !== 'Chart') return null
  const node = props.node
  const name = displayText({ key: node.a11y.name_key })
  if (name === null) return { visible: nodeVisible(node), invalid: true as const }
  const series: ChartSeries[] = []
  for (const entry of node.series) {
    const label = displayText(entry.label)
    if (label === null) return { visible: nodeVisible(node), invalid: true as const }
    const points = resolvePoints(entry.points)
    if (points === INVALID) return { visible: nodeVisible(node), invalid: true as const }
    series.push({
      label,
      points,
      ...(entry.unit !== undefined ? { unit: entry.unit } : {}),
    })
  }
  const description =
    node.a11y.description_key === undefined
      ? ''
      : (displayText({ key: node.a11y.description_key }) ?? '')
  return {
    visible: nodeVisible(node),
    invalid: false as const,
    name,
    description,
    series,
    variant: node.variant,
    xLabels: (node.x_labels ?? []).map((label, index) => displayText(label) ?? String(index + 1)),
    threshold: node.threshold ?? null,
  }
})

const metricCard = computed(() => {
  if (props.node.type !== 'Metric Card') return null
  const node = props.node
  const label = displayText(node.label)
  if (label === null) return { visible: nodeVisible(node), invalid: true as const }
  const rawValue = context.resolveValue(node.value)
  let value: number | string | null
  if (rawValue === null || rawValue === undefined) value = null
  else if (typeof rawValue === 'number') value = Number.isFinite(rawValue) ? rawValue : null
  else if (typeof rawValue === 'string' || typeof rawValue === 'boolean') value = String(rawValue)
  else return { visible: nodeVisible(node), invalid: true as const }

  let delta: string | null = null
  let deltaDirection: 'up' | 'down' | 'neutral' = 'neutral'
  if (node.delta !== undefined) {
    const rawDelta = context.resolveValue(node.delta.value)
    if (rawDelta === null || rawDelta === undefined) delta = null
    else if (typeof rawDelta === 'object') return { visible: nodeVisible(node), invalid: true as const }
    else delta = String(rawDelta)
    deltaDirection =
      node.delta.direction === 'up'
        ? 'up'
        : node.delta.direction === 'down'
          ? 'down'
          : 'neutral'
  }

  let sparkline: number[] = []
  if (node.sparkline !== undefined) {
    for (const source of node.sparkline) {
      const point = context.resolveValue(source)
      if (typeof point !== 'number' || !Number.isFinite(point)) {
        return { visible: nodeVisible(node), invalid: true as const }
      }
      sparkline.push(point)
    }
  }

  return {
    visible: nodeVisible(node),
    invalid: false as const,
    label,
    value,
    unit: node.unit ?? '',
    delta,
    deltaDirection,
    sparkline,
    status: node.status ?? '',
  }
})

const tabActive = ref<string>('')

const tabs = computed(() => {
  if (props.node.type !== 'Tabs') return null
  const node = props.node
  const items: TabItem[] = node.items.map((item) => ({
    id: item.id,
    label: displayText(item.label) ?? context.confinedErrorText,
  }))
  const labelKey = node.a11y?.name_key
  const label =
    labelKey === undefined ? '' : (displayText({ key: labelKey }) ?? context.confinedErrorText)
  return { visible: nodeVisible(node), items, label }
})

watch(
  () => props.node,
  (node) => {
    if (node.type !== 'Tabs') return
    const fallback = node.items[0]?.id ?? ''
    const valid = node.items.some((item) => item.id === tabActive.value)
    if (!valid && !(node.active !== undefined && node.active === tabActive.value)) {
      tabActive.value = node.active ?? fallback
    }
  },
  { immediate: true },
)

function tabsChildren(active: string): ViewTabItem['children'] {
  if (props.node.type !== 'Tabs') return []
  const item = props.node.items.find((candidate) => candidate.id === active)
  return item?.children ?? []
}

const columns = computed(() => {
  if (props.node.type !== 'Columns') return null
  const node = props.node
  return {
    visible: nodeVisible(node),
    count: compactViewport.value ? 1 : node.columns,
    children: node.children,
  }
})

const markdown = computed(() => {
  if (props.node.type !== 'Markdown') return null
  const node = props.node
  const resolved = context.resolveText(node.text)
  if (!resolved.ok) return { visible: nodeVisible(node), invalid: true as const }
  const labelKey = node.a11y?.name_key
  const label =
    labelKey === undefined ? '' : (displayText({ key: labelKey }) ?? context.confinedErrorText)
  return { visible: nodeVisible(node), invalid: false as const, text: resolved.text, label }
})

const editableFormNode = computed<ViewFormNode | null>(() => {
  if (props.node.type !== 'Form Layout' || props.node.editable !== true) return null
  return props.node
})

function onAction(actionId: string | null): void {
  if (actionId !== null) context.runAction(actionId)
}
</script>

<template>
  <!-- Confined render error: one node zone, never the raw key (I18N-001). -->
  <p v-if="!isVisible" class="pv-node pv-node--hidden" aria-hidden="true"></p>
  <template v-else>
    <!-- Panel -->
    <DsPanel
      v-if="panel !== null"
      class="pv-node"
      v-bind="panel.props"
      :aria-live="panel.live ?? undefined"
    >
      <p v-if="panel.titleFailed" class="pv-confined-error">{{ context.confinedErrorText }}</p>
      <ViewNodeRenderer v-for="child in panel.children" :key="child.id" :node="child" />
    </DsPanel>

    <!-- Text -->
    <p
      v-else-if="text !== null"
      class="pv-node pv-text"
      :class="`pv-text--${text.variant}`"
      :aria-live="text.live ?? undefined"
    >
      <span v-if="text.value === null" class="pv-confined-error">{{
        context.confinedErrorText
      }}</span>
      <template v-else>{{ text.value }}</template>
    </p>

    <!-- Badge -->
    <DsBadge
      v-else-if="badge !== null && badge.value !== null"
      class="pv-node"
      :label="badge.value"
      :variant="badge.variant"
      v-bind="badge.props"
      :aria-live="badge.live ?? undefined"
    />
    <p v-else-if="badge !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Status Indicator -->
    <DsStatusIndicator
      v-else-if="status !== null"
      class="pv-node"
      :state="status.state"
      :compact="status.compact"
      v-bind="status.props"
      :aria-live="status.live ?? undefined"
    />

    <!-- Table -->
    <DsTable
      v-else-if="table !== null"
      class="pv-node"
      :label="table.label"
      :columns="table.columns"
      :rows="table.rows"
      :density="table.density"
    />

    <!-- Data List -->
    <DsDataList
      v-else-if="dataList !== null"
      class="pv-node"
      :label="dataList.label"
      :items="dataList.items"
      :density="dataList.density"
    />

    <!-- Key Value List -->
    <DsKeyValueList
      v-else-if="keyValue !== null"
      class="pv-node"
      :items="keyValue.items"
      :aria-live="keyValue.live ?? undefined"
    />

    <!-- Button -->
    <DsButton
      v-else-if="button !== null && button.label !== null"
      class="pv-node"
      :variant="button.variant"
      :disabled="button.disabled"
      :loading="button.loading"
      :aria-label="button.name ?? undefined"
      @click="onAction(button.action)"
    >
      <component
        :is="icon(button.icon)"
        v-if="button.icon !== null"
        :size="16"
        aria-hidden="true"
      />
      {{ button.label }}
    </DsButton>
    <p v-else-if="button !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Form Layout editable (orbit.view/2, 15-08 §2.6) -->
    <EditableFormLayout
      v-else-if="editableFormNode !== null"
      class="pv-node"
      :node="editableFormNode"
    />

    <!-- Form Layout (read-only in v1, 03-06 §3) -->
    <div
      v-else-if="form !== null"
      class="pv-node pv-form"
      :class="{ 'pv-form--two-column': form.twoColumn }"
    >
      <template v-for="(field, index) in form.fields" :key="String(index)">
        <label class="pv-form__label">{{ field.label }}</label>
        <output class="pv-form__value" :class="{ 'pv-form__value--mono': field.mono }">
          {{ field.value }}
        </output>
        <p v-if="field.help !== null" class="pv-form__help">{{ field.help }}</p>
      </template>
    </div>

    <!-- Timeline -->
    <DsTimeline
      v-else-if="timeline !== null"
      class="pv-node"
      :items="timeline.items"
      :orientation="timeline.orientation"
    />

    <!-- Empty State -->
    <DsEmptyState
      v-else-if="emptyState !== null && emptyState.title !== null"
      class="pv-node"
      :icon="emptyState.icon"
      :title="emptyState.title"
      :primary-action="emptyState.hasAction"
      v-bind="emptyState.props"
      @action="onAction(emptyState.action ?? null)"
    />
    <p v-else-if="emptyState !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Error State -->
    <DsErrorState
      v-else-if="errorState !== null && errorState.title !== null"
      class="pv-node"
      :title="errorState.title"
      v-bind="errorState.props"
      :retry="true"
      :retry-label="errorState.title"
      @retry="onAction(errorState.action)"
    />
    <p v-else-if="errorState !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Skeleton Loader -->
    <div v-else-if="skeleton !== null" class="pv-node pv-skeleton" aria-hidden="true">
      <DsSkeleton
        v-for="index in skeleton.count"
        :key="String(index)"
        :variant="
          skeleton.shape === 'circle' ? 'circle' : skeleton.shape === 'row' ? 'rect' : 'text'
        "
      />
    </div>

    <!-- Chart (orbit.view/2) -->
    <DsChart
      v-else-if="chart !== null && !chart.invalid"
      class="pv-node"
      :series="chart.series"
      :name="chart.name"
      :description="chart.description"
      :variant="chart.variant"
      :x-labels="chart.xLabels"
      :threshold="chart.threshold"
    />
    <p v-else-if="chart !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Metric Card (orbit.view/2) -->
    <DsMetricCard
      v-else-if="metricCard !== null && !metricCard.invalid"
      class="pv-node"
      :label="metricCard.label"
      :value="metricCard.value"
      :unit="metricCard.unit"
      :delta="metricCard.delta"
      :delta-direction="metricCard.deltaDirection"
      :sparkline="metricCard.sparkline"
      :status="metricCard.status"
    />
    <p v-else-if="metricCard !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>

    <!-- Tabs (orbit.view/2) -->
    <DsTabs
      v-else-if="tabs !== null"
      class="pv-node"
      :items="tabs.items"
      :label="tabs.label"
      :model-value="tabActive"
      @update:model-value="tabActive = $event"
    >
      <template #default="{ active }">
        <ViewNodeRenderer
          v-for="child in tabsChildren(active)"
          :key="child.id"
          :node="child"
        />
      </template>
    </DsTabs>

    <!-- Columns (orbit.view/2) -->
    <div
      v-else-if="columns !== null"
      class="pv-node pv-columns"
      :style="{ '--pv-columns': String(columns.count) }"
    >
      <ViewNodeRenderer v-for="child in columns.children" :key="child.id" :node="child" />
    </div>

    <!-- Markdown (orbit.view/2) -->
    <DsMarkdown
      v-else-if="markdown !== null && !markdown.invalid"
      class="pv-node"
      :text="markdown.text"
      :label="markdown.label"
    />
    <p v-else-if="markdown !== null" class="pv-node pv-confined-error">
      {{ context.confinedErrorText }}
    </p>
  </template>
</template>

<style scoped>
.pv-node--hidden {
  display: none;
}

.pv-confined-error {
  margin: 0;
  padding: var(--orbit-space-2, 8px) var(--orbit-space-3, 12px);
  border: 1px dashed var(--orbit-color-amber-400);
  border-radius: var(--orbit-radius-sm, 6px);
  color: var(--orbit-color-text-muted);
}

.pv-text {
  margin: 0;
}

.pv-text--title-md {
  font-size: var(--orbit-font-size-md, 15px);
  font-weight: 600;
}

.pv-text--label {
  font-weight: 600;
}

.pv-text--mono-sm {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-font-size-sm, 13px);
}

.pv-text--caption,
.pv-text--body-sm {
  font-size: var(--orbit-font-size-sm, 13px);
}

.pv-form {
  display: grid;
  gap: var(--orbit-space-2, 8px);
}

.pv-form--two-column {
  grid-template-columns: 1fr 1fr;
}

.pv-form__label {
  font-weight: 600;
}

.pv-form__value {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.pv-form__value--mono {
  font-family: var(--orbit-font-mono);
}

.pv-form__help {
  margin: 0;
  color: var(--orbit-color-text-muted);
}

.pv-skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2, 8px);
}

.pv-columns {
  display: grid;
  grid-template-columns: repeat(var(--pv-columns, 1), minmax(0, 1fr));
  gap: var(--orbit-space-4, 16px);
  align-items: start;
}

@media (max-width: 1279px) {
  .pv-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
