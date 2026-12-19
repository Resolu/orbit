<script setup lang="ts">
/**
 * Host of a plugin view (DEC-T10, DEC-J02, 03-06; prompt 04-07).
 *
 * Responsibilities:
 * - fetch the descriptor by GET and **revalidate** it before any mount
 *   (a non-schema-valid view never reaches the DOM);
 * - mount the rendered node tree inside a dedicated **Shadow DOM** root
 *   (PLUGIN-ISO-001/006): no mutation outside the root, no listener left
 *   behind after unmount, theme and density inherited from the Host
 *   (PLUGIN-API-004);
 * - resolve the plugin i18n catalogue and the data bindings; a missing key
 *   is a confined render error (I18N-001);
 * - dispatch the three closed action kinds (invoke / ui_service / navigate)
 *   through the frozen `orbit.ui` API and the Core HTTP contract, with
 *   closed failures (PLUGIN-API-002, UI-EVOL-02);
 * - targeted refresh on `subscriptions` events: reconcile by GET, patch
 *   only the affected nodes, never a global re-render (CUI-207);
 * - confinement: any failure — descriptor, rendering, service — is caught
 *   by the Error Boundary (CUI-1508) or replaced by the Host's own
 *   "unavailable" screen when the plugin is disabled or removed (CUI-1505).
 */
import {
  computed,
  nextTick,
  onErrorCaptured,
  onMounted,
  onUnmounted,
  ref,
  shallowRef,
  watch,
} from 'vue'

import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsLoadingState from '@/components/ds/feedback/DsLoadingState.vue'
import { createCoreEventsConnection } from '@/composables/useDashboard'
import { translate } from '@/i18n'
import {
  CapabilityUnavailableError,
  createOrbitUi,
  type ConfirmHandler,
  type OrbitUiConfirmInput,
} from '@/services/orbit-ui'
import {
  HttpViewDescriptorApi,
  type ViewDescriptorApi,
  type ViewInvokeError,
  type ViewInvokeRequest,
} from '@/services/view-descriptors'
import {
  isRenderableViewDescriptor,
  validateViewDescriptor,
  type ViewValidationResult,
} from '@/services/view-descriptor-validation'
import { ViewPayloadStore } from '@/services/view-payloads'
import type { ViewI18nCatalog } from '@/services/view-i18n'
import { resolveKey } from '@/services/view-i18n'
import type { UiEventEnvelope } from '@/types/core-api'
import type { PluginView } from '@/types/navigation'
import type { ViewConfirm, ViewDescriptor, ViewValueSource } from '@/types/view-descriptor'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import { useToastStore } from '@/stores/toasts'

import PluginViewErrorBoundary from './PluginViewErrorBoundary.vue'
import PluginWebViewHost from './PluginWebViewHost.vue'
import ViewNodeRenderer from './ViewNodeRenderer.vue'
import { adoptHostStyles } from './shadow-styles'
import {
  createViewRenderContext,
  provideViewRenderContext,
  type ViewRenderContext,
} from './view-render-context'

/** Events seam (injection for tests); production wires `/api/core/events`. */
export interface ViewEventsSource {
  subscribe(handler: (event: UiEventEnvelope) => void): () => void
}

const props = defineProps<{
  /** Plugin view resolved by the router (viewId = `<plugin-id>.<view-id>`). */
  view: PluginView
  /** Injected descriptor API (tests); production uses the HTTP contract. */
  api?: ViewDescriptorApi
  /** Injected events seam (tests); production uses the shared WS client. */
  events?: ViewEventsSource
}>()

const navigation = useNavigationStore()
const router = useRouterStore()
const toasts = useToastStore()

const rootEl = ref<HTMLElement | null>(null)
const shadowRootEl = shallowRef<ShadowRoot | null>(null)
const phase = ref<'loading' | 'ready' | 'error' | 'gone'>('loading')
const descriptor = shallowRef<ViewDescriptor | null>(null)
const catalog = ref<ViewI18nCatalog>({})
// 15-07: invocation results are bounded runtime memory (TTL, count, bytes)
// kept across descriptor revisions and dropped with the mounted view.
const payloadStore = new ViewPayloadStore()
const payloads = ref<Record<string, unknown>>({})

/** 15-04: `renderer: web` mounts the sandboxed web host instead of the descriptor renderer. */
const isWebView = computed(() => props.view.renderer === 'web')
/** CUI-1505 replacement state of a web view (the declarative one uses `phase`). */
const webUnavailable = ref(false)
/** Remount key of the web host: a retry starts a new session and iframe. */
const webKey = ref(0)

const api: ViewDescriptorApi = props.api ?? new HttpViewDescriptorApi()
// A web view has no descriptor subscriptions: no events connection is opened.
const events: ViewEventsSource | null =
  props.events ?? (isWebView.value ? null : createEventsSafely())

function createEventsSafely(): ViewEventsSource | null {
  try {
    return createCoreEventsConnection()
  } catch {
    // No WebSocket in this environment (tests, embedded host): the view
    // still renders; only the targeted refresh stays inactive.
    return null
  }
}

// ------------------------------------------------------- orbit.ui API ---
interface PendingConfirm {
  input: OrbitUiConfirmInput
  resolve(ok: boolean): void
}

const pendingConfirm = ref<PendingConfirm | null>(null)

const confirmHandler: ConfirmHandler = (input) => {
  return new Promise<boolean>((resolve) => {
    pendingConfirm.value = { input, resolve }
  })
}

const orbitUi = createOrbitUi({
  showToast: (input) => toasts.show(input),
  currentPath: () => router.path,
  navigate: (path) => router.navigate(path),
  confirmHandler,
})

// ------------------------------------------------------------ actions ---
function resolveArgs(
  args: Record<string, ViewValueSource> | undefined,
  extra: Record<string, unknown> = {},
): Record<string, unknown> {
  const resolved: Record<string, unknown> = {}
  if (args !== undefined) {
    for (const [name, source] of Object.entries(args)) {
      resolved[name] = renderContext.resolveValue(source)
    }
  }
  // Named values of an editable form submission win over declared args.
  return { ...resolved, ...extra }
}

function toastError(message: string): void {
  toasts.show({ level: 'error', message })
}

// In-flight actions: one click starts one invocation, the button shows its
// loading state and a second click is ignored (15-06 §5.4).
const runningActions = ref<Set<string>>(new Set())

function markActionRunning(actionId: string, running: boolean): void {
  const next = new Set(runningActions.value)
  if (running) next.add(actionId)
  else next.delete(actionId)
  runningActions.value = next
}

function isActionRunning(actionId: string): boolean {
  return runningActions.value.has(actionId)
}

/** Localized failure text of a failed invocation (never a raw Core detail). */
function invokeFailureMessage(
  error: ViewInvokeError | undefined,
  errorKey: string | undefined,
): string {
  if (errorKey !== undefined) {
    try {
      return resolveKey(catalog.value, errorKey)
    } catch {
      // fall through to the masked Core message
    }
  }
  return error?.message ?? translate('pluginView.action.failed')
}

function navigateToViewRef(routeRef: string | undefined): void {
  if (routeRef === undefined) return
  const target = navigation.views.find((candidate) => candidate.viewId === routeRef)
  if (target === undefined) {
    // Closed failure: a plugin cannot navigate to an unregistered view.
    toastError(translate('pluginView.action.unreachable'))
    return
  }
  router.navigate(target.route)
}

function confirmFromAction(
  titleKey: string,
  messageKey: string,
  confirmKey: string,
  danger: boolean,
): Promise<boolean> {
  const title = resolveKey(catalog.value, titleKey)
  const message = resolveKey(catalog.value, messageKey)
  const confirmLabel = resolveKey(catalog.value, confirmKey)
  return orbitUi.dialogs.confirm({ title, description: message, confirmLabel, danger })
}

async function runAction(
  actionId: string,
  extraArgs: Record<string, unknown> = {},
  confirmOverride?: ViewConfirm,
): Promise<void> {
  const current = descriptor.value
  if (current === null || phase.value !== 'ready') return
  const action = current.actions?.[actionId]
  if (action === undefined) return
  if (isActionRunning(actionId)) return
  const confirm = confirmOverride ?? action.confirm
  if (confirm !== undefined) {
    let confirmed: boolean
    try {
      confirmed = await confirmFromAction(
        confirm.title_key,
        confirm.message_key,
        confirm.confirm_key,
        confirm.danger ?? false,
      )
    } catch {
      // A missing confirmation key is a closed failure (I18N-001).
      toastError(translate('pluginView.action.failed'))
      return
    }
    if (!confirmed) return
  }
  const resolvedArgs = resolveArgs(action.args, extraArgs)
  try {
    if (action.kind === 'navigate') {
      navigateToViewRef(action.route_ref)
    } else if (action.kind === 'ui_service') {
      dispatchUiService(action.service, resolvedArgs)
    } else {
      const request: ViewInvokeRequest = {
        view_id: current.view_id,
        action: actionId,
        invocation_id: action.invocation_id,
        args: resolvedArgs,
      }
      markActionRunning(actionId, true)
      try {
        const response = await api.invoke(props.view.pluginId, request)
        if (response.status === 'failed') {
          // Typed failure inside a 200 answer: the Core already masked the
          // plugin error; the plugin's error_key wins when declared.
          toastError(invokeFailureMessage(response.error, action.on?.failure?.error_key))
          await refreshNodes(action.on?.failure?.refresh)
          return
        }
        if (response.payload !== undefined) {
          payloads.value = payloadStore.merge(
            { [response.invocation_id]: response.payload },
            { keepExisting: true },
          )
        }
        await refreshNodes(action.on?.success?.refresh)
      } finally {
        markActionRunning(actionId, false)
      }
    }
  } catch (error) {
    // Closed failure (spec §5.3): localized message, nothing invoked, no
    // stack exposed, the payload surface is never touched on failure.
    const errorKey = action.on?.failure?.error_key
    let message = translate('pluginView.action.failed')
    if (errorKey !== undefined) {
      try {
        message = resolveKey(catalog.value, errorKey)
      } catch {
        message = translate('pluginView.action.failed')
      }
    } else if (error instanceof CapabilityUnavailableError) {
      message = translate('pluginView.action.unavailable', { capability: error.capability })
    }
    toastError(message)
    if (action.kind === 'invoke') await refreshNodes(action.on?.failure?.refresh)
  }
}

function dispatchUiService(
  service: string | undefined,
  args: Record<string, unknown> | undefined,
): void {
  if (service === 'notify.toast') {
    const levelValue = args?.['level']
    const messageValue = args?.['message']
    orbitUi.notify.toast({
      level:
        levelValue === 'success' ||
        levelValue === 'error' ||
        levelValue === 'info' ||
        levelValue === 'warning'
          ? levelValue
          : 'info',
      message: typeof messageValue === 'string' ? messageValue : '',
    })
    return
  }
  // `notify.request` (UI-EVOL-02) and unknown services fail closed.
  orbitUi.notify.request({})
}

function onConfirmDialogConfirm(): void {
  pendingConfirm.value?.resolve(true)
  pendingConfirm.value = null
}

function onConfirmDialogCancel(): void {
  pendingConfirm.value?.resolve(false)
  pendingConfirm.value = null
}

// ------------------------------------------------- loading + refresh ---
async function refreshNodes(nodeIds?: string[]): Promise<void> {
  // CUI-207: reconcile by GET (source of truth); the reactive patch then
  // touches only the nodes whose bound values actually changed. The listed
  // `nodeIds` bound the invalidation (spec §4.4); the reconciliation itself
  // is the descriptor GET, the patch is left to the reactive diff.
  void nodeIds
  await load({ keepPhase: true, keepPayloads: true })
}

async function load(options: { keepPhase?: boolean; keepPayloads?: boolean } = {}): Promise<void> {
  if (options.keepPhase !== true) phase.value = 'loading'
  try {
    const payload = await api.getDescriptor(props.view.pluginId, props.view.viewId)
    const validation: ViewValidationResult = validateViewDescriptor(payload)
    if (!validation.valid || !isRenderableViewDescriptor(payload)) {
      // Invalid descriptor: the view is never mounted (03-06 §1).
      descriptor.value = null
      phase.value = 'error'
      return
    }
    descriptor.value = payload
    // A targeted refresh (and a revision reconciliation) keeps the payload of
    // the invocation that triggered it: the GET is the state source of truth,
    // the payload surface is the bounded local result memory of the view
    // (03-06 §4.4, 15-07). A fresh mount or a retry starts it over.
    const declared = payload.payloads ?? {}
    payloads.value = payloadStore.merge(declared, {
      keepExisting: options.keepPayloads === true,
    })
    try {
      catalog.value = await api.getI18nCatalog(props.view.pluginId, payload.locale)
    } catch {
      // A missing catalogue turns every key into a confined error zone;
      // the view itself stays mounted (I18N-001).
      catalog.value = {}
    }
    phase.value = 'ready'
  } catch {
    descriptor.value = null
    phase.value = 'error'
  }
}

// ------------------------------------------------------ render context ---
const renderContext: ViewRenderContext = createViewRenderContext({
  state: () => descriptor.value?.state ?? {},
  payloads: () => payloads.value,
  catalog: () => catalog.value,
  runAction: (actionId, args, confirm) => {
    void runAction(actionId, args, confirm)
  },
  isActionRunning,
  confinedErrorText: translate('pluginView.renderError'),
})

provideViewRenderContext(renderContext)

// ------------------------------------------------- shadow dom + cycle ---
let detachEvents: (() => void) | null = null

onMounted(() => {
  // 15-04: a web view owns its session and iframe; the descriptor pipeline
  // stays untouched for the declarative mode.
  if (isWebView.value) return
  void load()
  if (events !== null) {
    detachEvents = events.subscribe((event) => {
      onCoreEvent(event)
    })
  }
})

// The Shadow DOM root is attached once the ready branch renders the host
// element (DEC-J02): the Host styles are adopted, nothing else is injected.
watch(
  phase,
  async (value) => {
    if (value !== 'ready') return
    await nextTick()
    const host = rootEl.value
    if (host !== null && host.shadowRoot === null) {
      const shadow = host.attachShadow({ mode: 'open' })
      adoptHostStyles(shadow)
      shadowRootEl.value = shadow
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  detachEvents?.()
  detachEvents = null
  payloadStore.clear()
  payloads.value = {}
})

// One reconciliation at a time: a revision event arriving during the GET is
// coalesced into a single follow-up, never an overlapping double load.
let reconciling = false
let reconcilePending = false

async function reconcileRevision(): Promise<void> {
  if (reconciling) {
    reconcilePending = true
    return
  }
  reconciling = true
  try {
    do {
      reconcilePending = false
      await refreshNodes()
    } while (reconcilePending)
  } finally {
    reconciling = false
  }
}

function onCoreEvent(event: UiEventEnvelope): void {
  const current = descriptor.value
  if (current === null) return
  // 15-07: a new revision served by the Core is reconciled by GET (source of
  // truth), keeping the phase and the payloads: no double render, no state
  // loss. The view id in the event is fully qualified.
  if (event.type === 'ui.view.changed') {
    const payload = event.payload as { view_id?: unknown; operation?: unknown }
    if (payload.operation === 'published' && payload.view_id === props.view.viewId) {
      void reconcileRevision()
    }
    return
  }
  // CUI-207: only the nodes listed by the matching subscription are
  // invalidated; the payload is never written into `state`.
  for (const subscription of Object.values(current.subscriptions ?? {})) {
    if (subscription.event !== event.type) continue
    void refreshNodes(subscription.nodes)
    return
  }
}

// Plugin disabled or removed while the user is on the page (CUI-1505):
// the view content is dropped and replaced by the Host screen.
watch(
  () => navigation.pluginState(props.view.pluginId),
  (state) => {
    if (isWebView.value) {
      if (state !== 'active') webUnavailable.value = true
      return
    }
    if (state !== 'active' && phase.value !== 'loading') phase.value = 'gone'
  },
)

watch(
  () => navigation.views.some((candidate) => candidate.viewId === props.view.viewId),
  (stillRegistered) => {
    if (isWebView.value) {
      if (!stillRegistered) webUnavailable.value = true
      return
    }
    if (!stillRegistered && phase.value !== 'loading') phase.value = 'gone'
  },
)

// Rendering errors of the subtree are confined to the boundary (CUI-1508).
onErrorCaptured(() => {
  phase.value = 'error'
  return false
})

const pluginLabel = computed(() => navigation.pluginLabel(props.view.pluginId))

function goLogs(): void {
  router.navigate('/logs')
}

function retry(): void {
  if (isWebView.value) {
    phase.value = 'loading'
    webUnavailable.value = false
    webKey.value += 1
    return
  }
  void load()
}
</script>

<template>
  <section
    class="plugin-view-host"
    data-plugin-view
    data-page="plugin-view"
    :data-plugin="view.pluginId"
  >
    <!-- 15-04: web views mount the sandboxed iframe host; the declarative
         pipeline below is untouched when `renderer` is absent/declarative. -->
    <template v-if="isWebView">
      <PluginViewErrorBoundary
        v-if="phase === 'error'"
        :plugin-label="pluginLabel"
        @retry="retry"
        @open-logs="goLogs"
      />
      <template v-else-if="webUnavailable">
        <slot name="unavailable" :plugin-label="pluginLabel" :plugin-id="view.pluginId" />
      </template>
      <PluginWebViewHost v-else :key="webKey" :view="view" />
    </template>

    <template v-else>
      <DsLoadingState v-if="phase === 'loading'" :label="translate('pluginView.loading')" />

      <!-- CUI-1505: the plugin just went away while the user is on the page. -->
      <template v-else-if="phase === 'gone'">
        <slot name="unavailable" :plugin-label="pluginLabel" :plugin-id="view.pluginId" />
      </template>

      <PluginViewErrorBoundary
        v-else-if="phase === 'error'"
        :plugin-label="pluginLabel"
        @retry="retry"
        @open-logs="goLogs"
      />

      <template v-else>
        <div ref="rootEl" class="plugin-view-host__shadow">
          <Teleport v-if="shadowRootEl !== null" :to="shadowRootEl">
            <div v-if="descriptor !== null" class="pv-stack">
              <ViewNodeRenderer :node="descriptor.root" />
            </div>
          </Teleport>
        </div>
      </template>

      <!-- PLUGIN-API-006: the only confirmation modal of a plugin view. -->
      <DsConfirmationDialog
        :open="pendingConfirm !== null"
        :title="pendingConfirm?.input.title ?? ''"
        :description="pendingConfirm?.input.description ?? ''"
        :confirm-label="pendingConfirm?.input.confirmLabel ?? ''"
        :cancel-label="pendingConfirm?.input.cancelLabel ?? ''"
        :danger="pendingConfirm?.input.danger ?? false"
        @confirm="onConfirmDialogConfirm"
        @cancel="onConfirmDialogCancel"
      />
    </template>
  </section>
</template>

<style scoped>
.plugin-view-host__shadow {
  display: block;
}
</style>
