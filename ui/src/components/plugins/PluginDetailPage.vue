<script setup lang="ts">
/**
 * `/plugins/{id}` page (prompt 04-06, CUI-507..511, CUI-207/208).
 *
 * Anatomy of UI 05 §2.2: header (state indicator + lifecycle actions gated
 * like the list) — Invalid / Failed alerts (CUI-510/511) with technical
 * details and recovery actions — adaptive tabs (CUI-508): Overview always,
 * Tools/API/MCP per declared capability kind, Views per registration, Logs
 * always, Configuration only when a config schema is declared, Permissions
 * (05-04, ui 05 §3.1: plugin grants as consumer + pending requests + audit
 * cross-links) — About side panel (CUI-507) — Data-space zone
 * (CUI-509: size only, Backup unavailable in v1, Purge behind CONFIRM-002
 * with the plugin **id** typed back).
 */
import { computed, onMounted, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsActionMenu from '@/components/ds/buttons/DsActionMenu.vue'
import DsBadge from '@/components/ds/data/DsBadge.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsCodeBlock from '@/components/ds/data/DsCodeBlock.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsEmptyState from '@/components/ds/data/DsEmptyState.vue'
import DsIconButton from '@/components/ds/buttons/DsIconButton.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsLogViewer from '@/components/ds/data/DsLogViewer.vue'
import DsPanel from '@/components/ds/cards/DsPanel.vue'
import DsRefDisplay from '@/components/ds/data/DsRefDisplay.vue'
import DsSegmented from '@/components/ds/buttons/DsSegmented.vue'
import DsSidePanel from '@/components/ds/layout/DsSidePanel.vue'
import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import type {
  KeyValueItem,
  LogLine,
  LogLevel,
  MenuItem,
  SegmentedOption,
} from '@/components/ds/types'
import { createCoreEventsConnection, usePluginDetail } from '@/composables/usePluginDetail'
import type { PluginDetailApi, PluginDetailEventsConnection } from '@/composables/usePluginDetail'
import { useViewport } from '@/composables/useViewport'
import { icon, ICON_SIZES } from '@/icons/registry'
import { CoreAdminApiClient } from '@/services/core-api'
import { pluginStateView, type PluginActionKind } from '@/services/plugin-states'
import { formatDataSize } from '@/services/plugins-data'
import type { PreferenceStore } from '@/services/preferences'
import { translate } from '@/i18n'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'

import PluginPermissionsTab from './PluginPermissionsTab.vue'
import PluginConfigForm from './PluginConfigForm.vue'

const props = defineProps<{
  pluginId: string
  /** Injected API client (tests); production uses the 04-04 contract. */
  api?: PluginDetailApi
  /** Injected events seam (tests); production wires `/api/core/events`. */
  events?: PluginDetailEventsConnection
  /** Injected preference store (tests); production uses the local adapter. */
  preferences?: PreferenceStore
}>()

const router = useRouterStore()
const navigation = useNavigationStore()
const viewport = useViewport()

const injectedEvents = props.events
const createdConnection = injectedEvents === undefined ? createCoreEventsConnection() : null
const eventsConnection: PluginDetailEventsConnection = injectedEvents ??
  createdConnection ?? { subscribe: () => () => {}, onStateChange: () => () => {} }

const controllerOptions: Parameters<typeof usePluginDetail>[0] = {
  pluginId: props.pluginId,
  events: eventsConnection,
}
if (props.api !== undefined) controllerOptions.api = props.api
if (props.preferences !== undefined) controllerOptions.preferences = props.preferences
const controller = usePluginDetail(controllerOptions)

// Configuration tab (15-10): the same admin client contract as the detail,
// injected in tests. The Core is the only writer; secrets stay masked.
const configApi: PluginDetailApi =
  props.api ?? new CoreAdminApiClient({ tokenProvider: () => null })

function getPluginConfig(pluginId: string) {
  return configApi.getPluginConfig(pluginId)
}

function savePluginConfig(
  pluginId: string,
  patch: Record<string, unknown>,
  ifRevision: string,
) {
  return configApi.updatePluginConfig(pluginId, patch, ifRevision)
}

function onConfigSaved(): void {
  void controller.reload()
}

const activeTab = ref('overview')
const openMenu = ref(false)
const purgeOpen = ref(false)
const uninstallOpen = ref(false)
const aboutOpen = ref(viewport.regime.value !== 'compact')

const highlighted = computed(() => navigation.lastHighlight === props.pluginId)

const detail = computed(() => controller.detail.value)
const stateView = computed(() => pluginStateView(controller.state.value))
const isInvalid = computed(() => controller.state.value === 'installed_invalid')
const isFailed = computed(() => controller.state.value === 'failed')
const isDegraded = computed(() => controller.state.value === 'degraded')
const label = computed(() => detail.value?.name ?? props.pluginId)

// CUI-1506: the cross-links to the plugin views are disabled while the
// plugin is inactive — the views themselves are not rendered by the Host.
const pluginActive = computed(() => navigation.pluginState(props.pluginId) === 'active')
const viewsDisabledTooltip = translate('plugins.detail.views.disabledTooltip')

function openView(route: string): void {
  if (!pluginActive.value) return
  navigate(route)
}

const errorDetailsJson = computed(() => {
  const cause = detail.value?.error_cause
  if (cause === null || cause === undefined) return null
  try {
    return JSON.stringify(cause, null, 2)
  } catch {
    return String(cause)
  }
})

// --------------------------------------------------- tabs (CUI-508) ---
const capabilityKinds = computed(() => {
  const kinds = new Set<string>()
  for (const capability of detail.value?.manifest?.capabilities ?? []) {
    kinds.add(capability.kind)
  }
  return kinds
})

const tabs = computed<SegmentedOption[]>(() => {
  const options: SegmentedOption[] = [
    { value: 'overview', label: translate('plugins.detail.tab.overview') },
  ]
  if (capabilityKinds.value.has('tool')) {
    options.push({ value: 'tools', label: translate('plugins.detail.tab.tools') })
  }
  if (capabilityKinds.value.has('api')) {
    options.push({ value: 'api', label: translate('plugins.detail.tab.api') })
  }
  if (capabilityKinds.value.has('mcp')) {
    options.push({ value: 'mcp', label: translate('plugins.detail.tab.mcp') })
  }
  if ((detail.value?.views.length ?? 0) > 0) {
    options.push({ value: 'views', label: translate('plugins.detail.tab.views') })
  }
  // Permissions tab (05-04): the plugin's grants as consumer, ui 05 §3.1.
  options.push({ value: 'permissions', label: translate('plugins.detail.tab.permissions') })
  options.push({ value: 'logs', label: translate('plugins.detail.tab.logs') })
  // Configuration tab: only when the plugin declares a config schema path.
  if (
    detail.value?.manifest?.config_schema_path !== null &&
    detail.value?.manifest?.config_schema_path !== undefined
  ) {
    options.push({ value: 'configuration', label: translate('plugins.detail.tab.configuration') })
  }
  return options
})

// ------------------------------------------------------ about panel ---
const aboutItems = computed<KeyValueItem[]>(() => {
  const manifest = detail.value?.manifest ?? null
  const fallback = translate('plugins.detail.about.unavailable')
  const items: KeyValueItem[] = [
    {
      label: translate('plugins.detail.about.version'),
      value: detail.value?.version ?? fallback,
      mono: true,
    },
  ]
  if (manifest?.author !== null && manifest?.author !== undefined) {
    items.push({ label: translate('plugins.detail.about.author'), value: manifest.author })
  }
  if (manifest?.license !== null && manifest?.license !== undefined) {
    items.push({ label: translate('plugins.detail.about.license'), value: manifest.license })
  }
  if (manifest?.homepage !== null && manifest?.homepage !== undefined) {
    items.push({ label: translate('plugins.detail.about.homepage'), value: manifest.homepage })
  }
  items.push({
    label: translate('plugins.detail.about.mode'),
    value: detail.value?.execution_mode ?? fallback,
    mono: true,
  })
  if (manifest !== null) {
    const orbit = [manifest.orbit_min, manifest.orbit_max]
      .filter((part) => part !== null && part !== undefined)
      .join(' → ')
    if (orbit !== '') {
      items.push({ label: translate('plugins.detail.about.orbit'), value: orbit, mono: true })
    }
    if (manifest.sdk_min !== null) {
      items.push({
        label: translate('plugins.detail.about.sdk'),
        value: manifest.sdk_min,
        mono: true,
      })
    }
  }
  if (detail.value?.installed_at !== null && detail.value?.installed_at !== undefined) {
    items.push({
      label: translate('plugins.detail.about.installedAt'),
      value: detail.value.installed_at,
      mono: true,
    })
  }
  return items
})

// ------------------------------------------------- capabilities (507) ---
interface CapabilityRow {
  kind: string
  name: string
  description: string
  link: string
}

const capabilities = computed<CapabilityRow[]>(() =>
  (detail.value?.manifest?.capabilities ?? []).map((capability) => ({
    kind: capability.kind,
    name: capability.name,
    description: capability.description ?? '',
    link:
      capability.kind === 'tool'
        ? '/tools'
        : capability.kind === 'api'
          ? '/api'
          : capability.kind === 'mcp'
            ? '/mcp'
            : '/capabilities',
  })),
)

const toolsList = computed(() => capabilities.value.filter((row) => row.kind === 'tool'))
const apiList = computed(() => capabilities.value.filter((row) => row.kind === 'api'))
const mcpList = computed(() => capabilities.value.filter((row) => row.kind === 'mcp'))

const recommendedPermissions = computed(() => detail.value?.manifest?.recommended_permissions ?? [])
const recommendedTools = computed(() => detail.value?.manifest?.recommended_tools ?? [])

// ------------------------------------------------------ data (509) ---
const dataSize = computed(() => {
  const data = detail.value?.data
  if (data === undefined || !data.data_dir_exists) return null
  return formatDataSize(data.size_bytes)
})

// ------------------------------------------------------ logs tab ---
function logLevelFromType(type: string): LogLevel {
  if (type.includes('error') || type.includes('failed') || type.includes('killed')) return 'error'
  if (type.includes('warning') || type.includes('degraded')) return 'warn'
  return 'info'
}

const logLines = computed<LogLine[]>(() =>
  (detail.value?.recent_events ?? []).map((event, index) => {
    const type = typeof event['type'] === 'string' ? event['type'] : 'event'
    const time =
      typeof event['timestamp'] === 'string'
        ? event['timestamp']
        : typeof event['ts'] === 'string'
          ? event['ts']
          : ''
    let message = type
    try {
      const data = event['data']
      if (data !== undefined && data !== null) message = `${type} ${JSON.stringify(data)}`
    } catch {
      // Non-serialisable payload: the type alone still identifies the line.
    }
    return {
      id: `event-${index}`,
      time,
      level: logLevelFromType(type),
      message,
    }
  }),
)

const healthLines = computed<LogLine[]>(() =>
  (controller.health.value?.history ?? []).map((sample, index) => ({
    id: `health-${index}`,
    time: sample.timestamp,
    level: sample.status === 'ok' ? 'info' : 'error',
    message: `${sample.event_type}: ${sample.status}${sample.cause === null ? '' : ` — ${sample.cause}`}`,
  })),
)

// -------------------------------------------------------- actions ---
function actionDisabled(action: PluginActionKind): boolean {
  return !(
    (action === 'activate' &&
      (controller.state.value === 'installed' || controller.state.value === 'disabled')) ||
    (action === 'deactivate' &&
      ['active', 'paused', 'degraded'].includes(controller.state.value)) ||
    (action === 'stop' && ['active', 'paused', 'degraded'].includes(controller.state.value)) ||
    (action === 'resume' && controller.state.value === 'paused')
  )
}

function actionTooltip(): string {
  if (stateView.value.transitioning) return translate('plugins.detail.transitionTooltip')
  return translate('plugins.detail.stateTooltip', {
    state: translate(stateView.value.labelKey).toLowerCase(),
  })
}

const menuHint = computed(() =>
  (['activate', 'deactivate', 'stop', 'resume'] as const).every(actionDisabled)
    ? actionTooltip()
    : null,
)

const menuItems = computed<MenuItem[]>(() => [
  {
    id: 'activate',
    label: translate('plugins.detail.action.activate'),
    disabled: actionDisabled('activate'),
  },
  {
    id: 'deactivate',
    label: translate('plugins.detail.action.deactivate'),
    disabled: actionDisabled('deactivate'),
  },
  { id: 'stop', label: translate('plugins.detail.action.stop'), disabled: actionDisabled('stop') },
  {
    id: 'resume',
    label: translate('plugins.detail.action.resume'),
    disabled: actionDisabled('resume'),
  },
  {
    id: 'uninstall',
    label: translate('plugins.detail.action.uninstall'),
    danger: true,
    separatorBefore: true,
    disabled: controller.state.value === 'uninstalled_data' || controller.state.value === 'absent',
  },
])

function onMenuSelect(item: MenuItem): void {
  openMenu.value = false
  if (item.id === 'uninstall') {
    uninstallOpen.value = true
    return
  }
  if (
    item.id === 'activate' ||
    item.id === 'deactivate' ||
    item.id === 'stop' ||
    item.id === 'resume'
  ) {
    const successKey: Record<string, string> = {
      activate: 'plugins.detail.action.activate',
      deactivate: 'plugins.detail.action.deactivate',
      stop: 'plugins.detail.action.stop',
      resume: 'plugins.detail.action.resume',
    }
    void controller.runAction(item.id, successKey[item.id] as never)
  }
}

function onUninstallConfirmed(): void {
  uninstallOpen.value = false
  void controller.runAction('uninstall', 'plugins.list.removed')
}

function onPurgeConfirmed(): void {
  purgeOpen.value = false
  void controller.runAction('purgeData', 'plugins.detail.data.purged')
}

function navigate(target: string): void {
  router.navigate(target)
}

onMounted(() => {
  controller.start()
  if (createdConnection !== null) {
    try {
      createdConnection.client.connect()
    } catch {
      // Transport unavailable: GET reconciliation still works.
    }
  }
})
</script>

<template>
  <section
    class="detail"
    :class="{
      'orbit-search-highlight': highlighted,
      'orbit-search-selected': highlighted,
    }"
    data-page="plugin-detail"
    data-search-target="plugin-detail"
    :aria-label="label"
  >
    <!-- CUI-208: the plugin was uninstalled while this page was open. -->
    <DsAlert
      v-if="controller.uninstalled.value"
      level="warning"
      :title="translate('plugins.detail.gone.title')"
      :description="translate('plugins.detail.gone.description')"
    >
      <template #default>
        <DsButton
          variant="secondary"
          :label="translate('plugins.detail.gone.action')"
          @click="navigate('/plugins')"
        >
          {{ translate('plugins.detail.gone.action') }}
        </DsButton>
      </template>
    </DsAlert>

    <template v-if="controller.loadFailed.value && detail === null">
      <DsEmptyState
        :title="translate('plugins.detail.loadFailed')"
        :description="translate('ds.error.description')"
        icon="error"
        :action-label="translate('ds.common.retry')"
        primary-action
        @action="controller.reload()"
      />
    </template>

    <template v-else-if="detail !== null">
      <header class="detail__header">
        <div class="detail__identity">
          <h1 class="detail__title">{{ label }}</h1>
          <span class="detail__id">{{ detail.plugin_id }}</span>
          <DsStatusIndicator
            :state="stateView.uiState"
            :object="label"
            :label="translate(stateView.labelKey)"
          />
        </div>
        <div class="detail__actions">
          <DsTooltip v-if="menuHint !== null" :label="menuHint">
            <DsIconButton :label="translate('ds.common.moreActions')" @click="openMenu = true">
              <component :is="icon('moreActions')" :size="ICON_SIZES.sm" aria-hidden="true" />
            </DsIconButton>
          </DsTooltip>
          <DsIconButton v-else :label="translate('ds.common.moreActions')" @click="openMenu = true">
            <component :is="icon('moreActions')" :size="ICON_SIZES.sm" aria-hidden="true" />
          </DsIconButton>
          <DsActionMenu
            :open="openMenu"
            :items="menuItems"
            @select="onMenuSelect"
            @close="openMenu = false"
          />
        </div>
      </header>

      <!-- CUI-510: invalid plugin. -->
      <DsAlert
        v-if="isInvalid"
        level="error"
        :title="translate('plugins.detail.invalid.title')"
        :description="translate('plugins.detail.invalid.description')"
      >
        <template #default>
          <div class="detail__alert-actions">
            <DsButton
              variant="primary"
              :label="translate('plugins.detail.invalid.fix')"
              @click="controller.runAction('activate', 'plugins.detail.action.activate')"
            >
              {{ translate('plugins.detail.invalid.fix') }}
            </DsButton>
            <DsButton variant="danger" @click="uninstallOpen = true">
              {{ translate('plugins.detail.invalid.uninstall') }}
            </DsButton>
          </div>
          <!-- ERR-003: technical details, collapsed behind a code block. -->
          <details v-if="errorDetailsJson !== null" class="detail__error-details">
            <summary>{{ translate('plugins.detail.errorDetails') }}</summary>
            <DsCodeBlock :code="errorDetailsJson" language="json" />
          </details>
        </template>
      </DsAlert>

      <!-- CUI-511: failed activation. -->
      <DsAlert
        v-else-if="isFailed"
        level="error"
        :title="translate('plugins.detail.failed.title')"
        :description="translate('plugins.detail.failed.description')"
      >
        <template #default>
          <p v-if="detail.cause !== null" class="detail__cause">
            <strong>{{ translate('plugins.detail.failed.cause') }} :</strong>
            {{ detail.cause }}
          </p>
          <div class="detail__alert-actions">
            <DsButton
              variant="primary"
              :label="translate('plugins.detail.failed.retry')"
              @click="controller.runAction('activate', 'plugins.detail.action.activate')"
            >
              {{ translate('plugins.detail.failed.retry') }}
            </DsButton>
            <DsButton
              variant="secondary"
              :disabled="actionDisabled('stop')"
              @click="controller.runAction('stop', 'plugins.detail.action.stop')"
            >
              {{ translate('plugins.detail.action.stop') }}
            </DsButton>
            <DsButton
              variant="secondary"
              :disabled="actionDisabled('deactivate')"
              @click="controller.runAction('deactivate', 'plugins.detail.action.deactivate')"
            >
              {{ translate('plugins.detail.action.deactivate') }}
            </DsButton>
          </div>
        </template>
      </DsAlert>

      <!-- COLOR-STATE-003: degraded = running + inline warning alert. -->
      <DsAlert
        v-else-if="isDegraded"
        level="warning"
        :title="translate(stateView.labelKey)"
        :description="detail.cause ?? ''"
      />

      <p v-if="detail.load_warnings.length > 0" class="detail__warnings">
        <strong>{{ translate('plugins.detail.warnings') }} :</strong>
        {{ detail.load_warnings.join(' · ') }}
      </p>

      <DsSegmented v-model="activeTab" class="detail__tabs" :options="tabs" label="Tabs" />

      <div class="detail__body">
        <div class="detail__main">
          <!-- Overview tab (always present). -->
          <template v-if="activeTab === 'overview'">
            <DsPanel :title="translate('plugins.detail.capabilities.title')">
              <p v-if="capabilities.length === 0" class="detail__hint">
                {{ translate('plugins.detail.capabilities.empty') }}
              </p>
              <ul v-else class="detail__list">
                <li
                  v-for="capability in capabilities"
                  :key="`${capability.kind}:${capability.name}`"
                >
                  <DsBadge :label="capability.kind" variant="mono" />
                  <span class="detail__capability-name">{{ capability.name }}</span>
                  <span v-if="capability.description !== ''" class="detail__hint">
                    {{ capability.description }}
                  </span>
                  <!-- CUI-106: each exposure links to its catalogue section. -->
                  <button type="button" class="detail__link" @click="navigate(capability.link)">
                    <component
                      :is="icon('externalLink')"
                      :size="ICON_SIZES.sm"
                      aria-hidden="true"
                    />
                  </button>
                </li>
              </ul>
            </DsPanel>

            <DsPanel
              v-if="recommendedPermissions.length > 0 || recommendedTools.length > 0"
              :title="translate('plugins.detail.recommended.title')"
            >
              <p class="detail__hint">{{ translate('plugins.detail.recommended.hint') }}</p>
              <div v-if="recommendedPermissions.length > 0" class="detail__recommendations">
                <h3 class="detail__section-title">
                  {{ translate('plugins.detail.recommended.permissions') }}
                </h3>
                <ul class="detail__list">
                  <li
                    v-for="permission in recommendedPermissions"
                    :key="permission"
                    class="detail__mono"
                  >
                    {{ permission }}
                  </li>
                </ul>
              </div>
              <div v-if="recommendedTools.length > 0" class="detail__recommendations">
                <h3 class="detail__section-title">
                  {{ translate('plugins.detail.recommended.tools') }}
                </h3>
                <ul class="detail__list">
                  <li v-for="tool in recommendedTools" :key="tool" class="detail__mono">
                    {{ tool }}
                  </li>
                </ul>
              </div>
            </DsPanel>

            <!-- Data space (CUI-509): sizes only, never content (CUI-1502). -->
            <DsPanel :title="translate('plugins.detail.data.title')">
              <p v-if="dataSize === null" class="detail__hint">
                {{ translate('plugins.detail.data.empty') }}
              </p>
              <template v-else>
                <p class="detail__data-size">
                  <span class="detail__section-title">
                    {{ translate('plugins.detail.data.size') }}
                  </span>
                  <span class="detail__mono">{{ dataSize }}</span>
                </p>
                <div class="detail__alert-actions">
                  <DsTooltip :label="translate('plugins.detail.data.backupUnavailable')">
                    <DsButton
                      variant="secondary"
                      disabled
                      :label="translate('plugins.detail.data.backup')"
                    >
                      {{ translate('plugins.detail.data.backup') }}
                    </DsButton>
                  </DsTooltip>
                  <DsButton variant="danger" @click="purgeOpen = true">
                    {{ translate('plugins.detail.data.purge') }}
                  </DsButton>
                </div>
              </template>
            </DsPanel>
          </template>

          <!-- Adaptive capability tabs (CUI-508). The tool names link to
               their /tools detail (CUI-106, prompt 06-03). -->
          <template v-else-if="activeTab === 'tools'">
            <p v-if="toolsList.length === 0" class="detail__hint">
              {{ translate('plugins.detail.tools.empty') }}
            </p>
            <ul v-else class="detail__list">
              <li v-for="capability in toolsList" :key="capability.name">
                <DsRefDisplay
                  :value="capability.name"
                  :link="`/tools/${encodeURIComponent(props.pluginId)}/${encodeURIComponent(capability.name)}`"
                  @navigate="router.navigate($event)"
                />
                <span v-if="capability.description !== ''" class="detail__hint">
                  {{ capability.description }}
                </span>
              </li>
            </ul>
          </template>
          <template v-else-if="activeTab === 'api'">
            <p v-if="apiList.length === 0" class="detail__hint">
              {{ translate('plugins.detail.api.empty') }}
            </p>
            <ul v-else class="detail__list">
              <li v-for="capability in apiList" :key="capability.name">
                <span class="detail__capability-name">{{ capability.name }}</span>
                <span v-if="capability.description !== ''" class="detail__hint">
                  {{ capability.description }}
                </span>
              </li>
            </ul>
          </template>
          <template v-else-if="activeTab === 'mcp'">
            <p v-if="mcpList.length === 0" class="detail__hint">
              {{ translate('plugins.detail.mcp.empty') }}
            </p>
            <ul v-else class="detail__list">
              <li v-for="capability in mcpList" :key="capability.name">
                <span class="detail__capability-name">{{ capability.name }}</span>
                <span v-if="capability.description !== ''" class="detail__hint">
                  {{ capability.description }}
                </span>
              </li>
            </ul>
          </template>
          <template v-else-if="activeTab === 'views'">
            <p v-if="detail.views.length === 0" class="detail__hint">
              {{ translate('plugins.detail.views.empty') }}
            </p>
            <ul v-else class="detail__list">
              <li v-for="view in detail.views" :key="view.view_id">
                <button
                  type="button"
                  class="detail__view-link"
                  :disabled="!pluginActive"
                  :title="pluginActive ? undefined : viewsDisabledTooltip"
                  @click="openView(view.route)"
                >
                  {{ view.label }}
                </button>
                <span class="detail__mono">{{ view.route }}</span>
              </li>
            </ul>
          </template>
          <template v-else-if="activeTab === 'configuration'">
            <PluginConfigForm
              :plugin-id="props.pluginId"
              :get-config="getPluginConfig"
              :save-config="savePluginConfig"
              @saved="onConfigSaved"
            />
          </template>

          <!-- Permissions tab (05-04, ui 05 §3.1). -->
          <PluginPermissionsTab
            v-else-if="activeTab === 'permissions'"
            :plugin-id="props.pluginId"
          />

          <!-- Logs tab: recent events + cross-link to /logs (UI 05 §2.2). -->
          <template v-else-if="activeTab === 'logs'">
            <DsLogViewer
              :lines="logLines"
              :title="translate('plugins.detail.tab.logs')"
              :max-lines="200"
            />
            <p v-if="logLines.length === 0" class="detail__hint">
              {{ translate('plugins.detail.logs.empty') }}
            </p>
            <div class="detail__alert-actions">
              <DsButton variant="secondary" @click="navigate('/logs')">
                {{ translate('plugins.detail.logs.link') }}
              </DsButton>
            </div>
          </template>
        </div>

        <!-- About side panel (CUI-507): open by default in regular/wide. -->
        <DsSidePanel
          v-if="aboutOpen"
          class="detail__about"
          :open="true"
          :title="translate('plugins.detail.about.title')"
          side="right"
          :overlay="viewport.regime.value === 'compact'"
          @close="aboutOpen = false"
        >
          <p v-if="detail.manifest?.description" class="detail__hint">
            {{ detail.manifest.description }}
          </p>
          <DsKeyValueList :items="aboutItems" />
          <DsPanel :title="translate('plugins.detail.health.title')" class="detail__health">
            <p class="detail__hint">
              {{ translate('plugins.detail.health.status') }} :
              {{ controller.health.value?.status ?? translate('plugins.detail.about.unavailable') }}
            </p>
            <template v-if="healthLines.length > 0">
              <h3 class="detail__section-title">
                {{ translate('plugins.detail.health.history') }}
              </h3>
              <ul class="detail__list">
                <li v-for="line in healthLines" :key="line.id" class="detail__mono">
                  {{ line.time }} — {{ line.message }}
                </li>
              </ul>
            </template>
            <p v-else class="detail__hint">{{ translate('plugins.detail.health.empty') }}</p>
          </DsPanel>
        </DsSidePanel>
      </div>

      <!-- Purge confirmation: CONFIRM-002 with the plugin **id** typed back. -->
      <DsConfirmationDialog
        :open="purgeOpen"
        :title="translate('plugins.detail.data.purge.title', { plugin: label })"
        :description="`${translate('plugins.detail.data.purge.description')} ${translate(
          'plugins.detail.data.purge.warning',
          { plugin: props.pluginId },
        )}`"
        :require-text="props.pluginId"
        :confirm-label="translate('plugins.detail.data.purge.confirm')"
        :cancel-label="translate('ds.common.cancel')"
        @confirm="onPurgeConfirmed"
        @cancel="purgeOpen = false"
      />

      <DsConfirmationDialog
        :open="uninstallOpen"
        :title="translate('plugins.detail.uninstall.title')"
        :description="translate('plugins.detail.uninstall.description', { plugin: label })"
        :confirm-label="translate('plugins.detail.uninstall.confirm')"
        :cancel-label="translate('ds.common.cancel')"
        @confirm="onUninstallConfirmed"
        @cancel="uninstallOpen = false"
      />
    </template>
  </section>
</template>

<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
  max-width: var(--orbit-layout-content-max);
  padding: var(--orbit-space-4);
  min-height: 0;
}

.detail__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--orbit-space-3);
}

.detail__identity {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--orbit-space-2);
}

.detail__title {
  margin: 0;
  font-size: var(--orbit-font-size-xl);
  font-weight: var(--orbit-font-weight-semibold);
}

.detail__id {
  font-family: var(--orbit-font-family-mono);
  font-size: var(--orbit-font-size-xs);
  color: var(--orbit-color-text-muted);
}

.detail__actions {
  position: relative;
  display: flex;
  align-items: center;
}

.detail__alert-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
  margin-top: var(--orbit-space-2);
}

.detail__cause {
  margin: var(--orbit-space-1) 0 0;
}

.detail__warnings {
  margin: 0;
  color: var(--orbit-color-text-secondary);
}

.detail__tabs {
  align-self: flex-start;
}

.detail__body {
  display: flex;
  align-items: flex-start;
  gap: var(--orbit-space-4);
  min-height: 0;
}

.detail__main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-4);
}

.detail__body > :deep(.ds-side-panel) {
  position: static;
  flex: 0 0 var(--orbit-layout-panel-default);
  width: var(--orbit-layout-panel-default);
  box-shadow: none;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
}

.detail__body > :deep(.ds-side-panel--overlay) {
  position: fixed;
  flex-basis: auto;
  z-index: var(--orbit-z-panel);
}

.detail__list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  font-size: var(--orbit-type-body-md-size);
}

.detail__list li {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--orbit-space-2);
}

.detail__capability-name {
  font-weight: var(--orbit-font-weight-medium);
}

.detail__mono {
  font-family: var(--orbit-font-family-mono);
  font-size: var(--orbit-type-body-sm-size);
}

.detail__hint {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.detail__section-title {
  margin: 0 0 var(--orbit-space-1);
  font-size: var(--orbit-type-body-md-size);
  font-weight: var(--orbit-font-weight-medium);
  color: var(--orbit-color-text-primary);
}

.detail__link {
  display: inline-flex;
  align-items: center;
  padding: 0;
  border: none;
  background: none;
  color: var(--orbit-color-text-muted);
  cursor: pointer;
}

.detail__link:hover,
.detail__link:focus-visible {
  color: var(--orbit-color-text-primary);
}

.detail__view-link {
  padding: 0;
  border: none;
  background: none;
  color: var(--orbit-color-text-primary);
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}

.detail__view-link:disabled {
  color: var(--orbit-color-text-muted);
  text-decoration: none;
  cursor: not-allowed;
}

.detail__data-size {
  display: flex;
  align-items: baseline;
  gap: var(--orbit-space-2);
  margin: 0 0 var(--orbit-space-2);
}

.detail__health {
  margin-top: var(--orbit-space-4);
}
</style>

<style scoped>
.detail__error-details summary {
  margin-top: var(--orbit-space-2);
  cursor: pointer;
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-body-sm-size);
}
</style>
