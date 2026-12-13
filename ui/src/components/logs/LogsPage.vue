<script setup lang="ts">
/**
 * /logs page (prompt 04-10, ui 12, CUI-1201..1205).
 *
 * Diagnostic log viewer (Core + plugins). NOT the AuditLog (CUI-1205/PERM-007):
 * audit lives at /permissions?tab=audit. Source identity is rendered from the
 * Core-computed `source`/`plugin_id` (CUI-1202), never from plugin-supplied
 * fields. Secrets are masked at write time by the Core (01-05, SEC-004) and
 * masked again here as defense in depth (CUI-1203).
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsDatePicker from '@/components/ds/forms/DsDatePicker.vue'
import DsDropdownButton from '@/components/ds/buttons/DsDropdownButton.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsLogViewer from '@/components/ds/data/DsLogViewer.vue'
import DsMultiSelect from '@/components/ds/forms/DsMultiSelect.vue'
import DsSearchInput from '@/components/ds/forms/DsSearchInput.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsSkeleton from '@/components/ds/data/DsSkeleton.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import type { LogLine, SelectOption } from '@/components/ds/types'
import { translate } from '@/i18n'
import { CoreAdminApiClient, CoreApiError } from '@/services/core-api'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'
import type { LogEntry } from '@/types/core-api'
import { maskFields, maskText, MASKED_NOTICE } from '@/utils/secrets-masking'

const router = useRouterStore()
const toasts = useToastStore()
const client = new CoreAdminApiClient({ tokenProvider: () => null })

const LOG_BUFFER_MAX = 10_000
const POLL_MS = 2000

const loading = ref(true)
const loadError = ref<string | null>(null)
const entries = ref<LogEntry[]>([])
const totalMatched = ref(0)
const truncatedServer = ref(false)
const retentionDays = ref(14)
const sourcesKnown = ref<string[]>(['core'])
const search = ref('')
const levelFilter = ref<string[]>([])
const sourceFilter = ref<string[]>([])
const periodMinutes = ref<number>(60)
const sinceDate = ref('')
const untilDate = ref('')
const paused = ref(false)
const follow = ref(true)
const pendingCount = ref(0)
const pendingEntries = ref<LogEntry[]>([])
const selectedId = ref<string | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null
let pollInFlight = false

const levelOptions = computed<SelectOption[]>(() => [
  { value: 'error', label: `${translate('ds.log.levels.error')} — error` },
  { value: 'warn', label: `${translate('ds.log.levels.warn')} — warn` },
  { value: 'info', label: `${translate('ds.log.levels.info')} — info` },
  { value: 'debug', label: `${translate('ds.log.levels.debug')} — debug` },
  { value: 'trace', label: `${translate('ds.log.levels.trace')} — trace` },
])

const sourceOptions = computed<SelectOption[]>(() => {
  const opts: SelectOption[] = [{ value: 'core', label: translate('logs.source.core') }]
  for (const source of sourcesKnown.value) {
    if (source === 'core') continue
    opts.push({ value: source, label: source, description: translate('logs.source.plugin') })
  }
  for (const source of sourceFilter.value) {
    if (!opts.some((o) => o.value === source)) opts.push({ value: source, label: source })
  }
  return opts
})

const periodOptions: SelectOption[] = [
  { value: '15', label: 'Last 15 min' },
  { value: '60', label: 'Last 60 min' },
  { value: '360', label: 'Last 6 hours' },
  { value: '1440', label: 'Last 24 hours' },
  { value: '0', label: 'All (by date)' },
]

const periodModel = computed<string>({
  get: () => String(periodMinutes.value),
  set: (value) => { periodMinutes.value = Number(value) },
})

function isoFromDate(date: string, endOfDay = false): string | undefined {
  if (!date) return undefined
  const d = new Date(`${date}T${endOfDay ? '23:59:59.999' : '00:00:00'}`)
  if (Number.isNaN(d.getTime())) return undefined
  return d.toISOString()
}

function computeSince(): string | undefined {
  if (periodMinutes.value > 0) return new Date(Date.now() - periodMinutes.value * 60_000).toISOString()
  return isoFromDate(sinceDate.value, false)
}
function computeUntil(): string | undefined {
  if (periodMinutes.value > 0) return undefined
  return isoFromDate(untilDate.value, true)
}
/** Build the period portion of the query without explicit `undefined` values
 * (`exactOptionalPropertyTypes`). */
function periodQuery(): { since?: string; until?: string } {
  const query: { since?: string; until?: string } = {}
  const since = computeSince()
  const until = computeUntil()
  if (since) query.since = since
  if (until) query.until = until
  return query
}

function normalizeLevel(level: string): LogLine['level'] {
  const v = level.toLowerCase()
  if (v === 'warning') return 'warn'
  if (v === 'critical' || v === 'fatal') return 'error'
  if (v === 'warn' || v === 'error' || v === 'debug' || v === 'trace' || v === 'info') return v
  return 'info'
}

function displaySource(entry: LogEntry): string {
  return entry.source === 'plugins' ? (entry.plugin_id ?? translate('logs.source.unknown')) : 'core'
}

const filteredEntries = computed(() => {
  const term = search.value.trim().toLowerCase()
  return entries.value.filter((entry) => {
    if (levelFilter.value.length > 0 && !levelFilter.value.includes(normalizeLevel(entry.level))) return false
    const sourceName = displaySource(entry)
    if (sourceFilter.value.length > 0) {
      const selected = new Set(sourceFilter.value)
      const matches = sourceName === 'core' ? selected.has('core') : selected.has(sourceName)
      if (!matches) return false
    }
    if (!term) return true
    const hay = [entry.message, entry.logger, sourceName, entry.plugin_id ?? '', ...Object.keys(entry.correlation), ...Object.values(entry.correlation), ...Object.entries(entry.fields).flatMap(([k, v]) => [k, String(v)]), entry.exception ?? '']
      .join('\n').toLowerCase()
    return hay.includes(term)
  })
})

const logLines = computed<LogLine[]>(() =>
  filteredEntries.value.map((entry) => ({
    id: entry.id,
    time: entry.ts,
    level: normalizeLevel(entry.level),
    message: maskText(entry.message),
  })),
)

const selectedEntry = computed(() => entries.value.find((entry) => entry.id === selectedId.value) ?? null)
const hasActiveFilters = computed(
  () => search.value.trim().length > 0 || levelFilter.value.length > 0 || sourceFilter.value.length > 0 || periodMinutes.value !== 60 || !!sinceDate.value || !!untilDate.value,
)
const showEmptyInitial = computed(() => !loading.value && !loadError.value && entries.value.length === 0 && !hasActiveFilters.value)
const showEmptyFiltered = computed(() => !loading.value && !loadError.value && filteredEntries.value.length === 0 && (entries.value.length > 0 || hasActiveFilters.value))

function mergeEntries(incoming: LogEntry[], mode: 'replace' | 'prepend'): void {
  const byId = new Map<string, LogEntry>()
  const ordered = mode === 'replace' ? incoming : [...incoming, ...entries.value]
  for (const entry of ordered) {
    if (!byId.has(entry.id)) byId.set(entry.id, entry)
  }
  const merged = [...byId.values()].sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : a.id < b.id ? 1 : -1))
  entries.value = merged.slice(0, LOG_BUFFER_MAX)
}

async function loadSources(): Promise<void> {
  try {
    const res = await client.listLogSources()
    sourcesKnown.value = res.sources.length > 0 ? res.sources : ['core']
  } catch { /* non-blocking */ }
}

async function loadLogs(): Promise<void> {
  loading.value = true
  loadError.value = null
  try {
    const [logs] = await Promise.all([
      client.listLogs({ ...periodQuery(), limit: LOG_BUFFER_MAX, order: 'desc' }),
      loadSources(),
    ])
    mergeEntries(logs.items, 'replace')
    totalMatched.value = logs.total
    truncatedServer.value = logs.truncated || logs.items.length >= LOG_BUFFER_MAX
    retentionDays.value = logs.retention_days
    pendingCount.value = 0
  } catch (error) {
    loadError.value = error instanceof CoreApiError ? error.message : String(error)
  } finally {
    loading.value = false
  }
}

async function pollNew(): Promise<void> {
  if (pollInFlight || !follow.value || loading.value || loadError.value) return
  pollInFlight = true
  try {
    const since = entries.value[0]?.ts ?? computeSince()
    const logs = await client.listLogs({ ...(since ? { since } : {}), ...(computeUntil() ? { until: computeUntil() as string } : {}), limit: 500, order: 'asc' })
    const known = new Set<string>()
    for (const entry of entries.value) known.add(entry.id)
    for (const entry of pendingEntries.value) known.add(entry.id)
    const fresh = logs.items.filter((e) => !known.has(e.id))
    if (fresh.length === 0) return
    const freshDesc = [...fresh].reverse()
    // While paused we keep the visible buffer frozen but still detect new
    // entries so the "n pending" counter and replay on resume work (CUI-1201).
    if (paused.value) {
      pendingEntries.value = [...freshDesc, ...pendingEntries.value].slice(0, LOG_BUFFER_MAX)
      pendingCount.value = pendingEntries.value.length
      return
    }
    mergeEntries(freshDesc, 'prepend')
  } catch { /* keep existing data */ } finally { pollInFlight = false }
}

function flushPending(): void {
  if (pendingEntries.value.length > 0) mergeEntries(pendingEntries.value, 'prepend')
  pendingEntries.value = []
  pendingCount.value = 0
}

function startPolling(): void { stopPolling(); pollTimer = setInterval(() => void pollNew(), POLL_MS) }
function stopPolling(): void { if (pollTimer !== null) clearInterval(pollTimer); pollTimer = null }

function togglePause(): void {
  paused.value = !paused.value
  if (!paused.value) { flushPending(); void pollNew() }
}
function toggleFollow(): void {
  follow.value = !follow.value
  if (follow.value) { paused.value = false; flushPending(); void pollNew() }
}
function resetFilters(): void {
  search.value = ''; levelFilter.value = []; sourceFilter.value = []; periodMinutes.value = 60; sinceDate.value = ''; untilDate.value = ''
}
function selectLine(line: LogLine): void { selectedId.value = line.id === selectedId.value ? null : String(line.id) }
function openAudit(): void { router.navigate('/permissions?tab=audit') }
function openPlugin(pluginId: string): void { router.navigate(`/plugins/${encodeURIComponent(pluginId)}`) }
function filterCorrelation(_key: 'request_id' | 'invocation_id', value: string): void { search.value = value; selectedId.value = null }

function downloadBlob(name: string, mime: string, content: string): void {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url)
}
function exportJsonl(): void {
  const lines = filteredEntries.value.map((entry) => {
    const masked = maskFields(entry.fields)
    return JSON.stringify({ ...entry, message: maskText(entry.message), fields: masked.fields, exception: entry.exception ? maskText(entry.exception) : entry.exception })
  }).join('\n')
  downloadBlob(`orbit-logs-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.jsonl`, 'application/x-ndjson', lines + (lines ? '\n' : ''))
  toasts.show({ level: 'success', title: translate('logs.exported'), message: translate('logs.export.jsonl') })
}
function exportTxt(): void {
  const text = filteredEntries.value.map((entry) => {
    const src = displaySource(entry)
    const corr = [entry.correlation.request_id ? `request_id=${entry.correlation.request_id}` : '', entry.correlation.invocation_id ? `invocation_id=${entry.correlation.invocation_id}` : ''].filter(Boolean).join(' ')
    return `${entry.ts} ${normalizeLevel(entry.level).toUpperCase().padEnd(5)} ${src} ${maskText(entry.message)}${corr ? ` (${corr})` : ''}`
  }).join('\n')
  downloadBlob(`orbit-logs-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.txt`, 'text/plain;charset=utf-8', text + (text ? '\n' : ''))
  toasts.show({ level: 'success', title: translate('logs.exported'), message: translate('logs.export.txt') })
}
async function copyEntry(): Promise<void> {
  if (!selectedEntry.value) return
  const masked = maskFields(selectedEntry.value.fields)
  const payload = JSON.stringify({ ...selectedEntry.value, message: maskText(selectedEntry.value.message), fields: masked.fields, exception: selectedEntry.value.exception ? maskText(selectedEntry.value.exception) : selectedEntry.value.exception }, null, 2)
  await navigator.clipboard?.writeText(payload)
  toasts.show({ level: 'success', title: translate('ds.common.copied'), message: translate('logs.copyEntry') })
}

const selectedFields = computed(() => {
  if (!selectedEntry.value) return [] as { key: string; value: string; masked: boolean }[]
  const masked = maskFields({ ...selectedEntry.value.fields, logger: selectedEntry.value.logger })
  return Object.entries(masked.fields).map(([key, value]) => ({ key, value: typeof value === 'string' ? value : JSON.stringify(value), masked: masked.maskedKeys.includes(key) }))
})
const selectedMessage = computed(() => (selectedEntry.value ? maskText(selectedEntry.value.message) : ''))
const selectedException = computed(() => (selectedEntry.value?.exception ? maskText(selectedEntry.value.exception) : ''))

watch([periodMinutes, sinceDate, untilDate], () => { void loadLogs() })
onMounted(() => { void loadLogs(); startPolling() })
onBeforeUnmount(() => { stopPolling() })
</script>

<template>
  <section class="logs" data-page="logs">
    <header class="logs__header">
      <div class="logs__heading">
        <div class="logs__title-row">
          <h1 class="logs__title">{{ translate('logs.title') }}</h1>
          <DsStatusIndicator :state="paused ? 'paused' : follow ? 'running' : 'idle'" object="logs" :label="paused ? translate('logs.paused') : follow ? translate('logs.live') : translate('logs.follow')" />
          <span v-if="pendingCount > 0 && paused" class="logs__pending">{{ translate('logs.pending', { count: pendingCount }) }}</span>
        </div>
        <p class="logs__description">{{ translate('logs.description') }}</p>
      </div>
      <div class="logs__header-actions">
        <DsButton variant="ghost" size="sm" @click="openAudit">{{ translate('logs.auditLink') }}</DsButton>
        <DsButton variant="secondary" size="sm" @click="loadLogs">{{ translate('logs.refresh') }}</DsButton>
      </div>
    </header>

    <DsAlert level="info" :description="translate('logs.auditLink.description')" />

    <div class="logs__toolbar">
      <div class="logs__search">
        <DsSearchInput v-model="search" :label="translate('logs.search.label')" :placeholder="translate('logs.search.placeholder')" :result-count="search.trim() ? filteredEntries.length : null" />
      </div>
      <DsMultiSelect v-model="levelFilter" :label="translate('logs.filter.level')" :options="levelOptions" :placeholder="translate('logs.filter.allLevels')" />
      <DsMultiSelect v-model="sourceFilter" :label="translate('logs.filter.source')" :options="sourceOptions" :placeholder="translate('logs.filter.allSources')" />
      <label class="logs__period">
        <span class="logs__period-label">{{ translate('logs.filter.period') }}</span>
        <select v-model="periodModel" class="logs__period-select" :aria-label="translate('logs.filter.period')">
          <option v-for="opt in periodOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
        </select>
      </label>
      <DsDatePicker v-if="periodMinutes === 0" v-model="sinceDate" :label="translate('logs.filter.since')" />
      <DsDatePicker v-if="periodMinutes === 0" v-model="untilDate" :label="translate('logs.filter.until')" />
      <DsButton variant="secondary" size="sm" :aria-pressed="paused ? 'true' : 'false'" @click="togglePause">{{ paused ? translate('ds.log.resume') : translate('logs.pause') }}</DsButton>
      <DsButton variant="secondary" size="sm" :aria-pressed="follow ? 'true' : 'false'" @click="toggleFollow">{{ follow ? translate('logs.follow') : translate('logs.resume') }}</DsButton>
      <DsDropdownButton
        :label="translate('logs.export')"
        :items="[{ id: 'jsonl', label: translate('logs.export.jsonl') }, { id: 'txt', label: translate('logs.export.txt') }]"
        @select="(item) => item.id === 'jsonl' ? exportJsonl() : exportTxt()"
      />
    </div>

    <div v-if="loading" class="logs__loading" aria-busy="true">
      <DsSkeleton variant="rect" height="28px" /><DsSkeleton variant="rect" height="28px" /><DsSkeleton variant="rect" height="28px" /><DsSkeleton variant="rect" height="28px" />
    </div>

    <DsErrorState v-else-if="loadError" :title="translate('logs.error.title')" :description="translate('logs.error.description')" :retry-label="translate('ds.common.retry')" @retry="loadLogs">
      <template #detail>{{ loadError }}</template>
    </DsErrorState>

    <DsEmptyState v-else-if="showEmptyInitial" :title="translate('logs.empty.initial.title')" :description="translate('logs.empty.initial.description')" icon="logs" />
    <DsEmptyState v-else-if="showEmptyFiltered" :title="translate('logs.empty.filtered.title')" :description="translate('logs.empty.filtered.description')" icon="search" :action-label="translate('logs.filter.reset')" primary-action @action="resetFilters" />

    <template v-else>
      <div class="logs__meta">
        <span>{{ translate('logs.showing', { count: filteredEntries.length }) }}</span>
        <span class="logs__retention">{{ translate('logs.retention', { days: retentionDays }) }}</span>
      </div>
      <DsAlert v-if="truncatedServer || entries.length >= LOG_BUFFER_MAX" level="warning" :description="translate('logs.truncated', { count: entries.length })" />
      <DsLogViewer :lines="logLines" :title="translate('logs.title')" :max-lines="LOG_BUFFER_MAX" height="calc(100vh - 340px)" :auto-scroll="follow && !paused" :hide-toolbar="true" :search-term="search" :selected-id="selectedId" @select="selectLine" />
    </template>

    <DsSidePanel :open="selectedEntry !== null" :title="translate('logs.detail.title')" @close="selectedId = null">
      <template v-if="selectedEntry">
        <div class="logs-detail">
          <DsKeyValueList :items="[{ label: translate('logs.detail.timestamp'), value: selectedEntry.ts, mono: true, copyable: true }, { label: translate('logs.detail.level'), value: normalizeLevel(selectedEntry.level).toUpperCase() }, { label: translate('logs.detail.source'), value: displaySource(selectedEntry), mono: selectedEntry.source === 'plugins', copyable: true }, { label: translate('logs.detail.logger'), value: selectedEntry.logger, mono: true, copyable: true }]" />
          <div class="logs-detail__badges">
            <DsBadge :label="selectedEntry.source === 'plugins' ? translate('logs.source.plugin') : translate('logs.source.core')" :variant="selectedEntry.source === 'plugins' ? 'accent' : 'neutral'" />
            <DsButton v-if="selectedEntry.plugin_id" variant="ghost" size="sm" @click="openPlugin(selectedEntry.plugin_id!)">{{ selectedEntry.plugin_id }}</DsButton>
          </div>
          <div class="logs-detail__section">
            <h3 class="logs-detail__heading">{{ translate('logs.detail.correlation') }}</h3>
            <div v-if="selectedEntry.correlation.request_id || selectedEntry.correlation.invocation_id" class="logs-detail__correlation">
              <button v-if="selectedEntry.correlation.request_id" type="button" class="logs-detail__link" @click="filterCorrelation('request_id', selectedEntry!.correlation.request_id)">{{ translate('logs.detail.requestId') }}: <code>{{ selectedEntry.correlation.request_id }}</code></button>
              <button v-if="selectedEntry.correlation.invocation_id" type="button" class="logs-detail__link" @click="filterCorrelation('invocation_id', selectedEntry!.correlation.invocation_id)">{{ translate('logs.detail.invocationId') }}: <code>{{ selectedEntry.correlation.invocation_id }}</code></button>
              <p class="logs-detail__hint">{{ translate('logs.detail.filterCorrelation') }}</p>
            </div>
            <p v-else class="logs-detail__muted">—</p>
          </div>
          <div class="logs-detail__section">
            <h3 class="logs-detail__heading">{{ translate('logs.column.message') }}</h3>
            <p class="logs-detail__message">{{ selectedMessage }}</p>
          </div>
          <div class="logs-detail__section">
            <h3 class="logs-detail__heading">{{ translate('logs.detail.fields') }}</h3>
            <DsKeyValueList v-if="selectedFields.length > 0" :items="selectedFields.map((f) => ({ label: f.key, value: f.value, mono: true, copyable: !f.masked }))" />
            <p v-else class="logs-detail__muted">—</p>
            <p v-if="selectedFields.some((f) => f.masked)" class="logs-detail__masked">{{ MASKED_NOTICE }}</p>
          </div>
          <div class="logs-detail__section">
            <h3 class="logs-detail__heading">{{ translate('logs.detail.payload') }}</h3>
            <DsCodeBlock v-if="selectedException" :code="selectedException" language="text" />
            <p v-else class="logs-detail__muted">{{ translate('logs.detail.noPayload') }}</p>
          </div>
          <div class="logs-detail__actions">
            <DsButton variant="secondary" size="sm" @click="copyEntry">{{ translate('logs.detail.copy') }}</DsButton>
            <DsButton v-if="selectedEntry.correlation.request_id || selectedEntry.correlation.invocation_id" variant="ghost" size="sm" @click="search = selectedEntry!.correlation.request_id || selectedEntry!.correlation.invocation_id || ''">{{ translate('logs.detail.openContext') }}</DsButton>
          </div>
        </div>
      </template>
    </DsSidePanel>
  </section>
</template>

<style scoped>
.logs { display: flex; flex-direction: column; gap: var(--orbit-space-4); }
.logs__header { display: flex; justify-content: space-between; gap: var(--orbit-space-4); align-items: flex-start; }
.logs__title-row { display: flex; align-items: center; gap: var(--orbit-space-3); flex-wrap: wrap; }
.logs__title { margin: 0; font-size: var(--orbit-type-title-lg-size); line-height: var(--orbit-type-title-lg-line-height); }
.logs__description { margin: var(--orbit-space-1) 0 0; color: var(--orbit-color-text-secondary); }
.logs__header-actions { display: flex; gap: var(--orbit-space-2); align-items: center; }
.logs__toolbar { display: flex; flex-wrap: wrap; gap: var(--orbit-space-3); align-items: flex-end; }
.logs__search { min-width: 280px; flex: 1 1 280px; }
.logs__period { display: flex; flex-direction: column; gap: var(--orbit-space-1); }
.logs__period-label { font-size: var(--orbit-type-label-size); color: var(--orbit-color-text-secondary); }
.logs__period-select { min-height: 32px; border: 1px solid var(--orbit-color-border-default); border-radius: var(--orbit-radius-sm); background: var(--orbit-color-surface-primary); color: var(--orbit-color-text-primary); padding: 0 var(--orbit-space-2); }
.logs__meta { display: flex; gap: var(--orbit-space-4); color: var(--orbit-color-text-secondary); font-size: var(--orbit-type-caption-size); }
.logs__retention { margin-left: auto; }
.logs__pending { color: var(--orbit-color-accent-300); font-size: var(--orbit-type-caption-size); }
.logs__loading { display: flex; flex-direction: column; gap: var(--orbit-space-2); }
.logs-detail { display: flex; flex-direction: column; gap: var(--orbit-space-4); }
.logs-detail__section { display: flex; flex-direction: column; gap: var(--orbit-space-2); }
.logs-detail__heading { margin: 0; font-size: var(--orbit-type-label-size); color: var(--orbit-color-text-secondary); }
.logs-detail__message { margin: 0; font-family: var(--orbit-font-mono); white-space: pre-wrap; word-break: break-word; }
.logs-detail__muted { margin: 0; color: var(--orbit-color-text-muted); }
.logs-detail__masked { margin: 0; color: var(--orbit-color-text-muted); font-size: var(--orbit-type-caption-size); }
.logs-detail__badges { display: flex; gap: var(--orbit-space-2); align-items: center; }
.logs-detail__correlation { display: flex; flex-direction: column; gap: var(--orbit-space-2); }
.logs-detail__link { padding: 0; border: none; background: none; color: var(--orbit-color-text-link); text-align: left; cursor: pointer; font: inherit; }
.logs-detail__hint { margin: 0; font-size: var(--orbit-type-caption-size); color: var(--orbit-color-text-muted); }
.logs-detail__actions { display: flex; gap: var(--orbit-space-2); flex-wrap: wrap; }
@media (max-width: 900px) { .logs__header { flex-direction: column; } .logs__retention { margin-left: 0; } }
</style>
