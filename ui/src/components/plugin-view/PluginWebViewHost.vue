<script setup lang="ts">
/**
 * Host of a **web** plugin view (15-01 §4/§6/§7, prompt 15-04).
 *
 * A web view is the plugin's own HTML/CSS/JS mounted in a sandboxed iframe with
 * an opaque origin: `sandbox="allow-scripts"` only, every permission refused,
 * no referrer, no token in the URL. The Host keeps the loopback token, opens a
 * short-lived asset session, and talks to the iframe through the nonce
 * handshake and the `orbit.ui.bridge/1` MessagePort (WebBridge).
 *
 * Responsibilities:
 * - session lifecycle: create on mount, renew while displayed, `DELETE` on
 *   unmount/failure (never a token or a ticket in the DOM around the iframe);
 * - iframe attributes and bounded height (`ui.resize`);
 * - handshake deadline, loading/error/gone states, retry with a new session;
 * - theme/density/reduced-motion forwarding as `theme.changed` notices;
 * - service methods of 15-05 (table `web-bridge-methods.ts`): each one is
 *   wired to a Host service, the declared capabilities come from the session
 *   (manifest), and everything is disposed with the view.
 *
 * The plugin script is never evaluated in the Host: it runs in the iframe.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'

import DsButton from '@/components/ds/buttons/DsButton.vue'
import DsConfirmationDialog from '@/components/ds/feedback/DsConfirmationDialog.vue'
import DsErrorState from '@/components/ds/feedback/DsErrorState.vue'
import DsLoadingState from '@/components/ds/feedback/DsLoadingState.vue'
import { createCoreEventsConnection } from '@/composables/useDashboard'
import { translate, type TranslationKey } from '@/i18n'
import { CoreAdminApiClient } from '@/services/core-api'
import {
  createBridgeMethodTable,
  type BridgeMethodTable,
} from '@/services/web-bridge-methods'
import {
  generateBridgeNonce,
  HANDSHAKE_TIMEOUT_MS,
  UI_RESIZE_MAX_HEIGHT,
  UI_RESIZE_MIN_HEIGHT,
} from '@/services/web-bridge-protocol'
import {
  readThemeSnapshot,
  WebBridge,
  type WebBridgeHandle,
  type WebBridgeOptions,
} from '@/services/web-bridge'
import {
  HttpWebSessionApi,
  pluginsApiBase,
  WebSessionError,
  type WebSession,
  type WebSessionApi,
} from '@/services/web-session'
import { useNavigationStore } from '@/stores/navigation'
import { useNotificationsStore } from '@/stores/notifications'
import { useRouterStore } from '@/stores/router'
import { useShellStore } from '@/stores/shell'
import { useToastStore } from '@/stores/toasts'
import type { PluginView } from '@/types/navigation'

const props = defineProps<{
  view: PluginView
  /** Injected session client (tests); production uses the HTTP contract. */
  sessionApi?: WebSessionApi
  /** Injected bridge factory (tests); production builds a real WebBridge. */
  bridgeFactory?: (options: WebBridgeOptions) => WebBridgeHandle
}>()

/**
 * Every permission is refused explicitly (15-01 §4.2): the clipboard and
 * dialogs go through the bridge, rendered by the Host.
 */
const IFRAME_ALLOW =
  "accelerometer 'none'; autoplay 'none'; camera 'none'; clipboard-read 'none'; clipboard-write 'none'; display-capture 'none'; encrypted-media 'none'; fullscreen 'none'; geolocation 'none'; gyroscope 'none'; hid 'none'; idle-detection 'none'; magnetometer 'none'; microphone 'none'; midi 'none'; payment 'none'; picture-in-picture 'none'; publickey-credentials-get 'none'; screen-wake-lock 'none'; serial 'none'; usb 'none'; web-share 'none'; xr-spatial-tracking 'none'"

const DEFAULT_FRAME_HEIGHT = 640

type WebFailureCode =
  | 'AUTH'
  | 'PERMISSION'
  | 'NOT_FOUND'
  | 'INACTIVE'
  | 'NETWORK'
  | 'HANDSHAKE'
  | 'NO_ENTRY'
  | 'BRIDGE'
  | 'RENEW'
  | 'UNKNOWN'

interface WebFailure {
  code: WebFailureCode
  detail: string | null
}

const FAILURE_COPY: Record<WebFailureCode, { title: TranslationKey; description: TranslationKey }> =
  {
    AUTH: {
      title: 'pluginWeb.error.auth.title',
      description: 'pluginWeb.error.auth.description',
    },
    PERMISSION: {
      title: 'pluginWeb.error.permission.title',
      description: 'pluginWeb.error.permission.description',
    },
    NOT_FOUND: {
      title: 'pluginWeb.error.notFound.title',
      description: 'pluginWeb.error.notFound.description',
    },
    INACTIVE: {
      title: 'pluginWeb.error.inactive.title',
      description: 'pluginWeb.error.inactive.description',
    },
    NETWORK: {
      title: 'pluginWeb.error.network.title',
      description: 'pluginWeb.error.network.description',
    },
    HANDSHAKE: {
      title: 'pluginWeb.error.handshake.title',
      description: 'pluginWeb.error.handshake.description',
    },
    NO_ENTRY: {
      title: 'pluginWeb.error.noEntry.title',
      description: 'pluginWeb.error.noEntry.description',
    },
    BRIDGE: {
      title: 'pluginWeb.error.bridge.title',
      description: 'pluginWeb.error.bridge.description',
    },
    RENEW: {
      title: 'pluginWeb.error.renew.title',
      description: 'pluginWeb.error.renew.description',
    },
    UNKNOWN: {
      title: 'pluginWeb.error.unknown.title',
      description: 'pluginWeb.error.unknown.description',
    },
  }

const navigation = useNavigationStore()
const router = useRouterStore()
const shell = useShellStore()
const toasts = useToastStore()
const notifications = useNotificationsStore()
/** No-cache Core permission consultation; the bridge fails closed on error. */
const permissionClient = new CoreAdminApiClient({ tokenProvider: () => null })

// Density is a Host preference (LAYOUT-014): forward every change to the
// iframe as a read-only `theme.changed` notice.
watch(
  () => shell.density,
  () => notifyTheme(),
)

const sessionApi: WebSessionApi = props.sessionApi ?? new HttpWebSessionApi()
const createBridge = (options: WebBridgeOptions): WebBridgeHandle =>
  props.bridgeFactory?.(options) ?? new WebBridge(options)

const phase = ref<'loading' | 'ready' | 'error'>('loading')
const failure = ref<WebFailure | null>(null)
const session = shallowRef<WebSession | null>(null)
const nonce = ref<string>('')
const iframeSrc = ref<string>('')
const iframeEl = ref<HTMLIFrameElement | null>(null)
const frameHeight = ref(DEFAULT_FRAME_HEIGHT)

interface PendingBridgeConfirm {
  title: string
  message: string
  confirmLabel: string
  cancelLabel?: string
  danger?: boolean
  resolve(confirmed: boolean): void
}

const pendingConfirm = ref<PendingBridgeConfirm | null>(null)

let bridge: WebBridgeHandle | null = null
let services: BridgeMethodTable | null = null
let eventsConnection: ReturnType<typeof createCoreEventsConnection> | null = null
let renewTimer: ReturnType<typeof setTimeout> | null = null
let handshakeTimer: ReturnType<typeof setTimeout> | null = null
let frameLoadCount = 0
let renewing = false
let themeObserver: MutationObserver | null = null
let motionQuery: MediaQueryList | null = null
let motionListener: ((event: MediaQueryListEvent) => void) | null = null
let focusBefore: Element | null = null

const pluginLabel = computed(() => navigation.pluginLabel(props.view.pluginId))
const viewTitle = computed(() => props.view.title || props.view.label)
const frameTitle = computed(() => `${viewTitle.value} — ${pluginLabel.value}`)
const failureCopy = computed<{ title: string; description: string }>(() => {
  const code = failure.value?.code ?? 'UNKNOWN'
  const copy = FAILURE_COPY[code]
  return { title: translate(copy.title), description: translate(copy.description) }
})
const isAuthFailure = computed(() => failure.value?.code === 'AUTH')

function buildIframeSrc(webSession: WebSession, handshakeNonce: string): string {
  const entry = webSession.entryPath
    .split('/')
    .filter((segment) => segment.length > 0)
    .map((segment) => encodeURIComponent(segment))
    .join('/')
  const base = pluginsApiBase().replace(/\/+$/, '')
  return `${base}/${encodeURIComponent(props.view.pluginId)}/ui/web/${encodeURIComponent(
    webSession.ticket,
  )}/${entry}#orbit=${handshakeNonce}`
}

function mapSessionError(error: unknown): WebFailure {
  if (error instanceof WebSessionError) {
    if (error.code === 'UNAUTHENTICATED') return { code: 'AUTH', detail: null }
    if (error.code === 'FORBIDDEN') return { code: 'PERMISSION', detail: null }
    if (error.code === 'NOT_FOUND') return { code: 'NOT_FOUND', detail: null }
    if (error.code === 'CONFLICT') return { code: 'INACTIVE', detail: error.reason }
    if (error.code === 'RATE_LIMITED') return { code: 'NETWORK', detail: error.reason }
    return { code: 'NETWORK', detail: error.reason }
  }
  return { code: 'UNKNOWN', detail: null }
}

function clearTimers(): void {
  if (renewTimer !== null) clearTimeout(renewTimer)
  renewTimer = null
  if (handshakeTimer !== null) clearTimeout(handshakeTimer)
  handshakeTimer = null
}

function closeSession(): void {
  const current = session.value
  session.value = null
  if (current === null) return
  // Departure closes the session; a failure here must not break unmount.
  void sessionApi.close(props.view.pluginId, props.view.viewId, current.sessionId).catch(() => {
    /* already revoked, expired or unreachable: nothing left to release */
  })
}

function stopRuntime(): void {
  clearTimers()
  // Pending dialogs are resolved before the port closes (never a leaked
  // promise), subscriptions are dropped and the event stream is closed.
  services?.dispose()
  services = null
  settleConfirm(false)
  bridge?.dispose('host-unmount')
  bridge = null
  closeEventsConnection()
  iframeSrc.value = ''
  closeSession()
}

function failWith(code: WebFailureCode, detail: string | null = null): void {
  failure.value = { code, detail }
  phase.value = 'error'
  stopRuntime()
}

function startHandshakeDeadline(): void {
  if (handshakeTimer !== null) clearTimeout(handshakeTimer)
  handshakeTimer = setTimeout(() => {
    handshakeTimer = null
    failWith('HANDSHAKE')
  }, HANDSHAKE_TIMEOUT_MS)
}

function scheduleRenewal(): void {
  if (renewTimer !== null) clearTimeout(renewTimer)
  const current = session.value
  if (current === null) return
  const delay = Math.max(1, current.renewAfterSeconds) * 1_000
  renewTimer = setTimeout(() => {
    renewTimer = null
    void renewSession()
  }, delay)
}

async function renewSession(): Promise<void> {
  const current = session.value
  if (current === null || phase.value !== 'ready' || renewing) return
  renewing = true
  try {
    const renewed = await sessionApi.renew(
      props.view.pluginId,
      props.view.viewId,
      current.sessionId,
    )
    if (session.value !== null && session.value.sessionId === current.sessionId) {
      session.value = { ...session.value, expiresAt: renewed.expiresAt }
      scheduleRenewal()
    }
  } catch {
    failWith('RENEW')
  } finally {
    renewing = false
  }
}

/**
 * Lazy Host event stream for `events.subscribe`: opened on the first
 * subscription, closed with the view. A missing WebSocket is a closed
 * failure (the bridge answers nothing rather than relaying foreign events).
 */
function ensureEventsConnection(): ReturnType<typeof createCoreEventsConnection> | null {
  if (eventsConnection !== null) return eventsConnection
  try {
    eventsConnection = createCoreEventsConnection()
    eventsConnection.client.connect()
    return eventsConnection
  } catch {
    eventsConnection = null
    return null
  }
}

function closeEventsConnection(): void {
  eventsConnection?.client.close()
  eventsConnection = null
}

function confirmFromBridge(input: Omit<PendingBridgeConfirm, 'resolve'>): Promise<boolean> {
  return new Promise<boolean>((resolve) => {
    pendingConfirm.value = { ...input, resolve }
  })
}

function settleConfirm(confirmed: boolean): void {
  pendingConfirm.value?.resolve(confirmed)
  pendingConfirm.value = null
}

/** Dispatch table of the bridge services for this session (15-05). */
function createServices(webSession: WebSession): BridgeMethodTable {
  return createBridgeMethodTable({
    pluginId: props.view.pluginId,
    viewId: props.view.viewId,
    sessionId: webSession.sessionId,
    views: () => navigation.views,
    pluginState: (pluginId) => navigation.pluginState(pluginId),
    navigate: (route) => router.navigate(route),
    checkPermission: async (consumer, capability) => {
      try {
        const answer = await permissionClient.checkPermission(consumer, capability)
        return answer.allowed === true
      } catch {
        // Fail closed: an unreachable Core is never an authorization.
        return false
      }
    },
    showToast: (input) => toasts.show(input),
    pushNotification: (input) => notifications.ingestBridgeNotification(input),
    confirm: (input) => confirmFromBridge(input),
    subscribeEvents: (listener) => {
      const connection = ensureEventsConnection()
      if (connection === null) return () => undefined
      return connection.subscribe((event) =>
        listener({ type: event.type, payload: event.payload }),
      )
    },
    sendNotice: (method, params) => {
      bridge?.notify(method, params)
    },
    // 15-10: the configuration seam of the bridge now reaches the admin
    // route (read/write); the write grant is still checked per call.
    configApi: {
      get: (pluginId, keys) => permissionClient.getPluginConfig(pluginId, keys),
      save: async (pluginId, patch, ifRevision) => {
        const result = await permissionClient.updatePluginConfig(pluginId, patch, ifRevision)
        return { saved: true as const, revision: result.revision, config: result.config }
      },
    },
  })
}

function notifyTheme(): void {
  bridge?.notify('theme.changed', { theme: readThemeSnapshot() })
}

function installThemeWatchers(): void {
  if (typeof MutationObserver !== 'undefined') {
    themeObserver = new MutationObserver(() => notifyTheme())
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme', 'data-density', 'data-contrast'],
    })
  }
  if (typeof globalThis.matchMedia === 'function') {
    motionQuery = globalThis.matchMedia('(prefers-reduced-motion: reduce)')
    motionListener = () => notifyTheme()
    motionQuery.addEventListener?.('change', motionListener)
  }
}

function removeThemeWatchers(): void {
  themeObserver?.disconnect()
  themeObserver = null
  if (motionQuery !== null && motionListener !== null) {
    motionQuery.removeEventListener?.('change', motionListener)
  }
  motionQuery = null
  motionListener = null
}

function startBridge(webSession: WebSession): void {
  bridge?.dispose('reload')
  services?.dispose()
  services = createServices(webSession)
  const handle = createBridge({
    nonce: nonce.value,
    target: () => iframeEl.value?.contentWindow ?? null,
    session: {
      session_id: webSession.sessionId,
      plugin_id: props.view.pluginId,
      view_id: props.view.viewId,
      locale: 'en',
    },
    theme: () => readThemeSnapshot(),
    // Declared capabilities (manifest, transported by the session): the
    // transport and the method table refuse everything else by default.
    capabilities: webSession.bridgeCapabilities ?? [],
    handlers: services.entries,
    onReady: () => {
      if (handshakeTimer !== null) clearTimeout(handshakeTimer)
      handshakeTimer = null
    },
    onResize: (height: number) => {
      frameHeight.value = Math.max(UI_RESIZE_MIN_HEIGHT, Math.min(UI_RESIZE_MAX_HEIGHT, height))
    },
    onClose: (reason: string) => {
      failWith('BRIDGE', reason)
    },
  })
  handle.start()
  bridge = handle
}

async function openSession(): Promise<void> {
  stopRuntime()
  failure.value = null
  frameLoadCount = 0
  frameHeight.value = DEFAULT_FRAME_HEIGHT
  if (props.view.webEntry === undefined || props.view.webEntry === '') {
    failWith('NO_ENTRY')
    return
  }
  phase.value = 'loading'
  let created: WebSession
  try {
    created = await sessionApi.create(props.view.pluginId, props.view.viewId)
  } catch (error) {
    failure.value = mapSessionError(error)
    phase.value = 'error'
    return
  }
  session.value = created
  nonce.value = generateBridgeNonce()
  phase.value = 'ready'
  await nextTick()
  startBridge(created)
  iframeSrc.value = buildIframeSrc(created, nonce.value)
  startHandshakeDeadline()
  scheduleRenewal()
}

function retry(): void {
  void openSession()
}

function goConnection(): void {
  router.navigate('/settings/connection')
}

/**
 * A `load` of the frame after the first one means the document was replaced:
 * the old port is dead, so the handshake is re-armed (same fragment nonce).
 *
 * The initial sequence is `about:blank` then the real entry document: the
 * second load therefore happens **after** a successful handshake and must not
 * re-arm the deadline (it used to close the live port and time out ten seconds
 * later). While the bridge is connected, the document is the one that
 * handshook; a later self-navigation of the iframe is not supported and ends
 * in the host error state (Retry opens a new session).
 */
function onFrameLoad(): void {
  frameLoadCount += 1
  if (frameLoadCount <= 1 || bridge === null) return
  if (bridge.connected) return
  bridge.resetHandshake(nonce.value)
  startHandshakeDeadline()
}

onMounted(() => {
  focusBefore = typeof document !== 'undefined' ? document.activeElement : null
  installThemeWatchers()
  void openSession()
})

onUnmounted(() => {
  removeThemeWatchers()
  stopRuntime()
  if (focusBefore instanceof HTMLElement && focusBefore.isConnected) {
    focusBefore.focus()
  }
  focusBefore = null
})

// A plugin disabled or a view removed while displayed unmounts this host
// (PluginViewHost replaces it with the CUI-1505 screen). The session is
// closed by onUnmounted; nothing else is needed here.
</script>

<template>
  <section
    class="plugin-web-view-host"
    data-plugin-web-view
    data-page="plugin-web-view"
    :data-plugin="view.pluginId"
  >
    <DsLoadingState v-if="phase === 'loading'" :label="translate('pluginWeb.loading')" />

    <DsErrorState
      v-else-if="phase === 'error'"
      :title="failureCopy.title"
      :description="failureCopy.description"
      :retry-label="translate('pluginWeb.error.retry')"
      @retry="retry"
    >
      <template v-if="isAuthFailure" #detail>
        <DsButton variant="secondary" @click="goConnection">
          {{ translate('pluginWeb.error.auth.action') }}
        </DsButton>
      </template>
    </DsErrorState>

    <div v-else class="plugin-web-view-host__frame">
      <header class="plugin-web-view-host__header">
        <h1 class="plugin-web-view-host__title">{{ viewTitle }}</h1>
        <span class="plugin-web-view-host__plugin">{{ pluginLabel }}</span>
        <span class="plugin-web-view-host__badge">{{ translate('pluginWeb.badge') }}</span>
      </header>
      <iframe
        ref="iframeEl"
        class="plugin-web-view-host__iframe"
        data-plugin-web-iframe
        :src="iframeSrc === '' ? undefined : iframeSrc"
        sandbox="allow-scripts"
        :allow="IFRAME_ALLOW"
        referrerpolicy="no-referrer"
        :title="frameTitle"
        loading="eager"
        :style="{ height: `${frameHeight}px` }"
        @load="onFrameLoad"
      />
      <!-- The dialog is rendered by the Host, never by the plugin
           (WEB-SEC-009, PLUGIN-API-006); one request at a time. -->
      <DsConfirmationDialog
        :open="pendingConfirm !== null"
        :title="pendingConfirm?.title ?? ''"
        :description="pendingConfirm?.message ?? ''"
        :confirm-label="pendingConfirm?.confirmLabel ?? ''"
        :cancel-label="pendingConfirm?.cancelLabel ?? ''"
        :danger="pendingConfirm?.danger ?? false"
        @confirm="settleConfirm(true)"
        @cancel="settleConfirm(false)"
      />
    </div>
  </section>
</template>

<style scoped>
.plugin-web-view-host {
  display: block;
}

.plugin-web-view-host__frame {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  padding: var(--orbit-space-2);
  background: var(--orbit-color-surface-primary);
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-md);
}

.plugin-web-view-host__header {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
  flex-wrap: wrap;
}

.plugin-web-view-host__title {
  margin: 0;
  font: inherit;
  font-weight: 600;
}

.plugin-web-view-host__plugin {
  color: var(--orbit-color-text-muted);
}

.plugin-web-view-host__badge {
  padding: 0 var(--orbit-space-1);
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-sm);
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-font-size-xs);
}

.plugin-web-view-host__iframe {
  display: block;
  width: 100%;
  min-height: 120px;
  border: 1px solid var(--orbit-color-border-subtle);
  border-radius: var(--orbit-radius-sm);
  background: var(--orbit-color-surface-primary);
}
</style>
