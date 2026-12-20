<script setup lang="ts">
import { ref } from 'vue'

import {
  DsActivityFeed,
  DsAlert,
  DsAvatar,
  DsBadge,
  DsButton,
  DsButtonGroup,
  DsCard,
  DsChart,
  DsCheckbox,
  DsCodeBlock,
  DsConfirmationDialog,
  DsConnectionStatus,
  DsDataList,
  DsDatePicker,
  DsDropdownButton,
  DsEmptyState,
  DsErrorState,
  DsEventStream,
  DsFormLayout,
  DsIconButton,
  DsKeyValueList,
  DsLiveActivity,
  DsLoadingState,
  DsLogViewer,
  DsMarkdown,
  DsMetricCard,
  DsMultiSelect,
  DsPanel,
  DsProgress,
  DsRadioGroup,
  DsSearchInput,
  DsSegmented,
  DsSelect,
  DsSidePanel,
  DsSkeleton,
  DsSlider,
  DsSplitButton,
  DsStatusIndicator,
  DsSuccessState,
  DsTable,
  DsTabs,
  DsTextarea,
  DsTextInput,
  DsTimeline,
  DsToastHost,
  DsToggle,
  DsTooltip,
} from '@/components/ds'
import type {
  DataListItem,
  FeedItem,
  FunctionalState,
  LogLine,
  MenuItem,
  StreamEvent,
  TableColumn,
  TimelineItem,
} from '@/components/ds'
import { FUNCTIONAL_STATES } from '@/components/ds'
import { icon, ICON_SIZES } from '@/icons/registry'
import { useToastStore } from '@/stores/toasts'

const toasts = useToastStore()

const menuItems: MenuItem[] = [
  { id: 'duplicate', label: 'Duplicate', icon: 'copy' },
  { id: 'export', label: 'Export', icon: 'externalLink' },
  { id: 'delete', label: 'Delete', icon: 'close', danger: true, separatorBefore: true },
]

const columns: TableColumn[] = [
  { key: 'name', label: 'Name', priority: 'primary', sortable: true },
  { key: 'state', label: 'State' },
  { key: 'duration', label: 'Duration', align: 'right', mono: true, sortable: true },
  { key: 'hash', label: 'Hash', priority: 'secondary', mono: true },
]
const rows = Array.from({ length: 8 }, (_, index) => ({
  id: `row-${index + 1}`,
  name: `Execution ${index + 1}`,
  state: index % 3 === 0 ? 'completed' : index % 3 === 1 ? 'running' : 'failed',
  duration: `${index * 3 + 1}.2s`,
  hash: `a1b2c3d4e5f6${index}`,
}))
const manyRows = Array.from({ length: 250 }, (_, index) => ({
  id: `bulk-${index + 1}`,
  name: `Bulk row ${index + 1}`,
  state: 'completed',
  duration: `${index}.0s`,
  hash: `deadbeef${index}`,
}))
const selection = ref<string[]>([])
const sortKey = ref<string | null>(null)
const sortDirection = ref<'asc' | 'desc' | null>(null)

const dataList: DataListItem[] = [
  { id: 'a', title: 'plugin-loader', meta: 'Core · running', icon: 'plugConnected' },
  { id: 'b', title: 'hello-world', meta: 'Plugin · completed', icon: 'task' },
  { id: 'c', title: 'mcp-gateway', meta: 'Core · paused', icon: 'pause' },
]
const dataSelection = ref<string[]>([])

const kvItems = [
  {
    label: 'Identifier',
    value: '0192ab34-cd56-7ef8-9012-3456789abcde',
    mono: true,
    copyable: true,
  },
  { label: 'Path', value: '/var/lib/orbit/plugins/hello-world', mono: true, copyable: true },
  { label: 'Version', value: '1.4.2' },
]

const timeline: TimelineItem[] = [
  {
    id: 't1',
    label: 'Agent created',
    state: 'completed',
    time: new Date(Date.now() - 3600_000).toISOString(),
  },
  {
    id: 't2',
    label: 'Run started',
    state: 'running',
    time: new Date(Date.now() - 120_000).toISOString(),
    meta: 'step 2/5',
  },
  {
    id: 't3',
    label: 'Run failed',
    state: 'failed',
    time: new Date(Date.now() - 60_000).toISOString(),
  },
]

const feed: FeedItem[] = [
  {
    id: 'f1',
    text: 'Plugin hello-world activated',
    time: new Date(Date.now() - 300_000).toISOString(),
  },
  {
    id: 'f2',
    text: 'Task "build-ui" completed',
    time: new Date(Date.now() - 60_000).toISOString(),
  },
]

const logLines: LogLine[] = Array.from({ length: 14 }, (_, index) => ({
  id: `l${index}`,
  time: new Date(Date.now() - (14 - index) * 1000).toISOString(),
  level: (['info', 'debug', 'warn', 'error', 'trace'] as const)[index % 5] ?? 'info',
  message:
    index === 7
      ? 'Failed to reach plugin hello-world: connection refused after 300 ms'
      : `Core event #${index} processed in ${index + 2} ms`,
}))

const events: StreamEvent[] = Array.from({ length: 10 }, (_, index) => ({
  id: `e${index}`,
  type: ['plugin.activated', 'task.started', 'task.completed'][index % 3] ?? 'plugin.activated',
  message: `Event ${index + 1}`,
  time: new Date(Date.now() - (10 - index) * 1000).toISOString(),
}))

const text = ref('orbit-core')
const textarea = ref('Describe the change…')
const select = ref<string | null>('running')
const manySelect = ref<string | null>('option-1')
const multi = ref<string[]>(['alpha'])
const checkbox = ref(true)
const radio = ref('daily')
const toggle = ref(true)
const slider = ref(40)
const date = ref<string | null>(new Date().toISOString().slice(0, 10))
const search = ref('')
const segmented = ref('all')

const dialogOpen = ref(false)
const typedDialogOpen = ref(false)
const panelOpen = ref(false)
const panelWidth = ref(320)

// 15-09 — chart, tabs and Markdown showcase.
const galleryTab = ref('history')
const galleryTabItems = [
  { id: 'history', label: 'History' },
  { id: 'config', label: 'Configuration' },
  { id: 'errors', label: 'Errors', error: true },
]
const chartSeries = [
  { label: 'Latency', unit: 'ms', points: [12, 18, 15, 22, 19, 24] },
  { label: 'Errors', points: [1, 0, 2, 1, 3, 2] },
]
const chartLabels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const markdownSample = [
  '## Advice',
  '',
  'Sleep was **steady** this week, with one _short_ night.',
  '',
  '- Average: `7.4 h`',
  '- Open the [dashboard](/dashboard) for details.',
  '- A [refused external link](https://example.com) stays plain text.',
].join('\n')

function confirmDialog(): void {
  dialogOpen.value = false
  showToast('success')
}

function confirmTypedDialog(): void {
  typedDialogOpen.value = false
  showToast('success')
}

const selectOptions = [
  { value: 'running', label: 'Running' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
]
const manyOptions = Array.from({ length: 14 }, (_, index) => ({
  value: `option-${index + 1}`,
  label: `Option ${index + 1}`,
}))
const multiOptions = [
  { value: 'alpha', label: 'Alpha' },
  { value: 'beta', label: 'Beta' },
  { value: 'gamma', label: 'Gamma' },
]
const radioOptions = [
  { value: 'daily', label: 'Daily', description: 'Every day at 09:00' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'manual', label: 'Manual' },
]
const segmentedOptions = [
  { value: 'all', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'failed', label: 'Failed' },
]

function showToast(level: 'info' | 'success' | 'warning' | 'error'): void {
  toasts.show({
    level,
    title: `${level[0]?.toUpperCase()}${level.slice(1)}`,
    message:
      level === 'error'
        ? 'Critical failure persists until closed.'
        : 'Reference toast from the gallery.',
    critical: level === 'error',
  })
}

function stateStyle(state: FunctionalState): Record<string, string> {
  return {
    '--orbit-color-state-dot': `var(--orbit-color-state-${state}-dot)`,
    '--orbit-color-state-text': `var(--orbit-color-state-${state}-text)`,
  }
}
</script>

<template>
  <main class="ds-gallery">
    <header class="ds-gallery__header">
      <h1 class="ds-gallery__title">Orbit Design System — component gallery</h1>
      <p class="ds-gallery__intro">
        Internal reference for review (V-*): every catalogue component, its variants and states.
        Open with <code>?gallery</code> in development.
      </p>
    </header>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Actions</h2>
      <div class="ds-gallery__stack">
        <DsButton variant="primary">Primary</DsButton>
        <DsButton variant="secondary">Secondary</DsButton>
        <DsButton variant="tertiary">Tertiary</DsButton>
        <DsButton variant="ghost">Ghost</DsButton>
        <DsButton variant="danger">Danger</DsButton>
        <DsButton variant="primary" loading>Loading</DsButton>
        <DsButton variant="primary" disabled>Disabled</DsButton>
        <DsIconButton label="Copy" @click="showToast('info')">
          <component :is="icon('copy')" :size="ICON_SIZES.sm" />
        </DsIconButton>
        <DsIconButton label="Selected" selected>
          <component :is="icon('check')" :size="ICON_SIZES.sm" />
        </DsIconButton>
        <DsButtonGroup label="View actions">
          <DsButton variant="secondary">Day</DsButton>
          <DsButton variant="secondary">Week</DsButton>
        </DsButtonGroup>
        <DsSegmented v-model="segmented" :options="segmentedOptions" label="Filter" />
        <DsSplitButton label="Deploy" :items="menuItems" @action="showToast('success')" />
        <DsDropdownButton label="More" :items="menuItems" @select="showToast('info')" />
        <DsTooltip label="Tooltip after 300 ms" description="Rich description">
          <DsButton variant="secondary">Hover me</DsButton>
        </DsTooltip>
      </div>
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Forms</h2>
      <div class="ds-gallery__grid">
        <DsFormLayout label="Reference form">
          <DsTextInput
            v-model="text"
            label="Identifier"
            required
            mono
            hint="Technical values use the mono font"
          />
          <DsTextInput
            v-model="text"
            label="Invalid field"
            error="This value is required"
            required
          />
          <DsTextInput v-model="text" label="Read-only" readonly />
          <DsTextInput v-model="text" label="Disabled" disabled />
          <DsTextarea v-model="textarea" label="Description" hint="Ctrl+Enter submits" />
          <DsSelect v-model="select" label="State" :options="selectOptions" required />
          <DsSelect v-model="manySelect" label="Searchable select" :options="manyOptions" />
          <DsMultiSelect v-model="multi" label="Plugins" :options="multiOptions" />
          <DsSearchInput v-model="search" label="Search" :result-count="search ? 3 : null" />
          <DsDatePicker v-model="date" label="Run date" />
        </DsFormLayout>
        <div class="ds-gallery__case">
          <DsCheckbox v-model="checkbox" label="Enabled" description="Applies immediately" />
          <DsCheckbox :model-value="false" indeterminate label="Partially selected" />
          <DsCheckbox :model-value="false" label="Disabled" disabled />
          <DsCheckbox :model-value="false" label="Read only" readonly />
          <DsRadioGroup v-model="radio" legend="Schedule" :options="radioOptions" />
          <DsToggle v-model="toggle" label="Auto-scroll" description="Suspend while reading" />
          <DsSlider v-model="slider" label="Threshold" :min="0" :max="100" :step="5" />
        </div>
      </div>
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Feedback</h2>
      <div class="ds-gallery__stack">
        <DsButton variant="secondary" @click="showToast('info')">Info toast</DsButton>
        <DsButton variant="secondary" @click="showToast('success')">Success toast</DsButton>
        <DsButton variant="secondary" @click="showToast('warning')">Warning toast</DsButton>
        <DsButton variant="danger" @click="showToast('error')">Critical error toast</DsButton>
        <DsButton variant="danger" @click="dialogOpen = true">Delete agent…</DsButton>
        <DsButton variant="danger" @click="typedDialogOpen = true">Reset configuration…</DsButton>
      </div>
      <div class="ds-gallery__grid">
        <DsAlert level="info" title="Information" description="Inline, never blocking." />
        <DsAlert level="success" title="Success" description="The operation completed." />
        <DsAlert level="warning" title="Partial data" description="Some sources did not respond." />
        <DsAlert level="error" title="Failure" description="The Core is unreachable." dismissible />
      </div>
      <div class="ds-gallery__grid">
        <DsErrorState
          description="The agent list could not be loaded."
          @retry="showToast('info')"
        />
        <DsLoadingState />
        <DsSuccessState description="Plugins are up to date." />
      </div>
      <DsToastHost />
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Tables and lists</h2>
      <DsTable
        v-model="selection"
        v-model:sort-key="sortKey"
        v-model:sort-direction="sortDirection"
        label="Executions"
        :columns="columns"
        :rows="rows"
        selectable
      />
      <DsTable label="Dense table" :columns="columns" :rows="rows" density="compact" />
      <DsTable label="Loading table" :columns="columns" :rows="[]" loading />
      <DsTable label="Empty table" :columns="columns" :rows="[]" />
      <DsTable
        label="Partial table"
        :columns="columns"
        :rows="rows"
        partial-error="Two shards did not respond."
      />
      <DsTable
        label="Virtualised table (250 rows)"
        :columns="columns"
        :rows="manyRows"
        selectable
      />
      <div class="ds-gallery__grid">
        <DsDataList v-model="dataSelection" label="Plugins" :items="dataList" selectable />
        <DsKeyValueList :items="kvItems" />
      </div>
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Cards and metrics</h2>
      <div class="ds-gallery__grid">
        <DsCard title="Card">Standard card, border only.</DsCard>
        <DsCard title="Interactive" interactive>Clickable card with focus ring.</DsCard>
        <DsCard title="Selected" selected>Selected card.</DsCard>
        <DsCard title="Failed card" failed>Failure border + glyph.</DsCard>
        <DsCard title="With actions">
          <template #actions>
            <DsIconButton label="More" size="sm">
              <component :is="icon('moreActions')" :size="ICON_SIZES.sm" />
            </DsIconButton>
          </template>
          Card body.
        </DsCard>
      </div>
      <div class="ds-gallery__grid">
        <DsMetricCard label="Active agents" :value="12" delta="+2" delta-direction="up" />
        <DsMetricCard label="Failed tasks" :value="3" delta="-1" delta-direction="down" />
        <DsMetricCard label="Queue depth" :value="0" delta="0" />
        <DsMetricCard label="Unavailable metric" :value="null" unit="ms" />
      </div>
      <div class="ds-gallery__grid">
        <DsPanel title="Panel">
          <p>Panel content uses the surface level 1.</p>
          <template #actions>
            <DsButton size="sm" variant="ghost">Action</DsButton>
          </template>
        </DsPanel>
        <DsCard title="No nested cards">
          <p>Cards never contain another card (SURF-002).</p>
        </DsCard>
      </div>
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Data display</h2>
      <div class="ds-gallery__stack">
        <DsRefDisplay value="tool:core.http-request@1" />
        <DsRefDisplay value="plugin:github-connector" link="/plugins/github-connector" />
      </div>
      <div class="ds-gallery__stack">
        <DsBadge label="Neutral" />
        <DsBadge label="Accent" variant="accent" />
        <DsBadge label="0123456789abcdef" variant="mono" />
        <DsBadge label="This label is far too long to fit" />
      </div>
      <div class="ds-gallery__stack">
        <DsStatusIndicator
          v-for="state in FUNCTIONAL_STATES"
          :key="state"
          :state="state"
          object="Task #12"
        />
      </div>
      <div class="ds-gallery__stack">
        <DsStatusIndicator state="unknown" compact object="Unknown compact" />
        <DsAvatar name="Ada Lovelace" :size="16" />
        <DsAvatar name="Ada Lovelace" :size="20" />
        <DsAvatar name="Ada Lovelace" :size="24" />
        <DsAvatar name="Ada Lovelace" :size="32" status="Running" />
      </div>
      <div class="ds-gallery__stack">
        <DsProgress :value="40" label="Build progress" />
        <DsProgress :value="null" label="Indeterminate" />
        <DsProgress :value="70" failed label="Failed operation" />
        <DsProgress :value="60" variant="ring" />
      </div>
      <div class="ds-gallery__grid">
        <div class="ds-gallery__case">
          <span class="ds-gallery__case-label">Skeleton</span>
          <DsSkeleton variant="title" width="60%" />
          <DsSkeleton variant="text" />
          <DsSkeleton variant="text" width="80%" />
          <DsSkeleton variant="circle" width="32px" />
        </div>
        <DsEmptyState
          title="No results"
          description="Reset the filters to see all executions."
          icon="search"
          action-label="Reset filters"
        />
        <div class="ds-gallery__case">
          <span class="ds-gallery__case-label">Timeline</span>
          <DsTimeline :items="timeline" />
        </div>
      </div>
      <DsActivityFeed :items="feed" label="Activity" />
      <DsLogViewer :lines="logLines" title="Core logs" />
      <DsCodeBlock
        language="json"
        :code="`{\n  &quot;plugin&quot;: &quot;hello-world&quot;,\n  &quot;state&quot;: &quot;running&quot;\n}`"
      />
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Charts, tabs and rich text</h2>
      <div class="ds-gallery__grid">
        <DsChart
          name="Latency and errors over the week"
          description="Two series with a threshold."
          :series="chartSeries"
          :x-labels="chartLabels"
          :threshold="20"
        />
        <DsChart name="Errors per day" :series="[chartSeries[1]!]" variant="bar" />
        <DsChart name="Latency sparkline" :series="[chartSeries[0]!]" variant="sparkline" :height="40" />
        <DsChart name="Empty chart" :series="[]" />
      </div>
      <DsTabs v-model="galleryTab" :items="galleryTabItems" label="Reference tabs">
        <template #default="{ active }">
          <p>{{ active }} panel content.</p>
        </template>
      </DsTabs>
      <DsTabs v-model="galleryTab" :items="galleryTabItems" variant="pills" label="Pills tabs">
        <template #default="{ active }">
          <p>{{ active }} panel content (pills).</p>
        </template>
      </DsTabs>
      <DsMarkdown :text="markdownSample" label="Reference Markdown" />
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Monitoring</h2>
      <div class="ds-gallery__stack">
        <DsConnectionStatus status="connected" />
        <DsConnectionStatus status="reconnecting" :attempts="{ current: 3, max: 10 }" />
        <DsConnectionStatus
          status="disconnected"
          :last-data-at="new Date(Date.now() - 120_000).toISOString()"
        />
        <DsLiveActivity :active="true" />
        <DsLiveActivity :active="true" :paused="true" />
      </div>
      <DsEventStream :events="events" connection="connected" />
      <DsEventStream
        :events="events.slice(0, 4)"
        connection="reconnecting"
        :last-data-at="new Date().toISOString()"
      />
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Layout</h2>
      <div class="ds-gallery__stack">
        <DsButton variant="secondary" @click="panelOpen = true">Open side panel</DsButton>
        <span class="ds-gallery__case-label">Persisted width: {{ panelWidth }}px</span>
      </div>
      <DsSidePanel
        :open="panelOpen"
        title="Execution detail"
        @update:width="panelWidth = $event"
        @close="panelOpen = false"
      >
        <p>Resizable panel: drag the 4 px handle, use arrow keys, double-click to reset.</p>
        <DsKeyValueList :items="kvItems" />
      </DsSidePanel>
    </section>

    <section class="ds-gallery__section">
      <h2 class="ds-gallery__section-title">Interface states matrix</h2>
      <div class="ds-gallery__grid">
        <div
          v-for="state in [
            'idle',
            'pending',
            'running',
            'paused',
            'completed',
            'failed',
            'cancelled',
            'offline',
            'unknown',
          ] as FunctionalState[]"
          :key="state"
          class="ds-gallery__case"
          :style="stateStyle(state)"
        >
          <span class="ds-gallery__case-label">{{ state }}</span>
          <DsStatusIndicator :state="state" />
        </div>
      </div>
    </section>

    <DsConfirmationDialog
      :open="dialogOpen"
      title="Delete agent “builder”?"
      description="This action is irreversible. The agent history will be removed."
      confirm-label="Delete agent"
      @confirm="confirmDialog"
      @cancel="dialogOpen = false"
    />
    <DsConfirmationDialog
      :open="typedDialogOpen"
      title="Reset configuration?"
      description="Type the exact name to enable the destructive action."
      confirm-label="Reset configuration"
      require-text="reset"
      @confirm="confirmTypedDialog"
      @cancel="typedDialogOpen = false"
    />
  </main>
</template>
