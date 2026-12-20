<script setup lang="ts">
/**
 * Desktop host bar (13-02, refined 13-04).
 *
 * Rendered by the shell only inside the Tauri desktop client. It exposes the
 * strictly host-level capabilities of technology/05 §4: start/stop the local
 * Core (sidecar, DEC-T11) and open the Orbit home, logs or plugins directory.
 * Every action on a *running* Core still goes through the common API; the bar
 * only observes the process and checks version compatibility through
 * `GET /api/core/version`.
 *
 * State is intentionally split: "managed" means this desktop session started
 * the Core sidecar; "reachable" means the configured Core endpoint answers.
 * Start is hidden when a Core is already reachable (including external/manual
 * Cores). Stop is only available for a sidecar managed by this session.
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { translate } from '@/i18n'
import { fetchHealth } from '@/services/health'
import {
  checkCoreCompatibility,
  coreStatus,
  isDesktopHost,
  openLogs,
  openOrbitHome,
  openPlugins,
  startCore,
  stopCore,
  type CoreStatus,
  type CoreVersionReport,
} from '@/services/desktop-host'

const props = withDefaults(defineProps<{ pollIntervalMs?: number }>(), {
  pollIntervalMs: 3000,
})
const emit = defineEmits<{ 'core-started': []; 'core-stopped': [] }>()

const status = ref<CoreStatus | null>(null)
const reachable = ref<boolean | null>(null)
const busy = ref<'start' | 'stop' | null>(null)
const error = ref<string | null>(null)
const compatibility = ref<CoreVersionReport | null>(null)

let timer: ReturnType<typeof setInterval> | null = null

const managedRunning = computed(() => status.value?.running ?? false)
const externalReachable = computed(() => !managedRunning.value && reachable.value === true)
const canStart = computed(() => !managedRunning.value && reachable.value === false)
const canStop = computed(() => managedRunning.value)
const statusLabel = computed(() => {
  if (managedRunning.value) {
    return translate('desktop.host.runningManaged', { pid: status.value?.pid ?? '?' })
  }
  if (reachable.value === true) return translate('desktop.host.runningExternal')
  if (reachable.value === false) return translate('desktop.host.stopped')
  return translate('desktop.host.unknown')
})

const compatibilityWarning = computed(() => {
  const report = compatibility.value
  if (report === null || report.verdict === 'compatible') return null
  if (report.coreVersion === null) return translate('desktop.host.compat.unknown')
  // The range bounds come from the shell; they are only displayed, never trusted.
  if (report.verdict === 'too-old') {
    return translate('desktop.host.compat.tooOld', {
      version: report.coreVersion,
      min: report.minVersion ?? '?',
    })
  }
  if (report.verdict === 'too-new') {
    return translate('desktop.host.compat.tooNew', {
      version: report.coreVersion,
      max: report.maxVersionExclusive ?? '?',
    })
  }
  return translate('desktop.host.compat.unknown')
})

/** Probe the configured Core endpoint. Network/auth/parse failures mean "not reachable". */
async function probeReachability(): Promise<boolean> {
  try {
    const snapshot = await fetchHealth()
    return snapshot.reason !== 'network'
  } catch {
    return false
  }
}

function applyStatus(next: CoreStatus): void {
  const wasRunning = managedRunning.value
  status.value = next
  if (next.running && !wasRunning) {
    emit('core-started')
    void refreshCompatibility()
  } else if (!next.running && wasRunning) {
    compatibility.value = null
    emit('core-stopped')
  }
}

async function poll(): Promise<void> {
  try {
    const [nextStatus, nextReachable] = await Promise.all([coreStatus(), probeReachability()])
    reachable.value = nextReachable
    applyStatus(nextStatus)
    // A reachable Core (managed or external) is enough to evaluate compatibility.
    if ((nextStatus.running || nextReachable) && compatibility.value === null) {
      void refreshCompatibility()
    }
    if (!nextStatus.running && !nextReachable) {
      compatibility.value = null
    }
  } catch {
    status.value = null
    reachable.value = null
  }
}

async function refreshCompatibility(): Promise<void> {
  compatibility.value = null
  compatibility.value = await checkCoreCompatibility()
}

async function onStart(): Promise<void> {
  busy.value = 'start'
  error.value = null
  try {
    applyStatus(await startCore())
    // The sidecar may need a moment before /health answers; refresh state.
    reachable.value = await probeReachability()
    if (reachable.value) void refreshCompatibility()
  } catch (cause) {
    error.value = translate('desktop.host.startFailed', { detail: describe(cause) })
  } finally {
    busy.value = null
  }
}

async function onStop(): Promise<void> {
  busy.value = 'stop'
  error.value = null
  try {
    applyStatus(await stopCore())
    reachable.value = await probeReachability()
  } catch (cause) {
    error.value = translate('desktop.host.stopFailed', { detail: describe(cause) })
  } finally {
    busy.value = null
  }
}

async function open(target: 'home' | 'logs' | 'plugins'): Promise<void> {
  error.value = null
  try {
    if (target === 'home') await openOrbitHome()
    else if (target === 'logs') await openLogs()
    else await openPlugins()
  } catch (cause) {
    error.value = translate('desktop.host.openFailed', {
      target: translate(
        target === 'home'
          ? 'desktop.host.openHome'
          : target === 'logs'
            ? 'desktop.host.openLogs'
            : 'desktop.host.openPlugins',
      ),
      detail: describe(cause),
    })
  }
}

/** Host errors are already human messages (Rust `Result<_, String>`). */
function describe(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause)
}

onMounted(() => {
  if (!isDesktopHost()) return
  void poll()
  timer = setInterval(() => void poll(), props.pollIntervalMs)
})

onUnmounted(() => {
  if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
})
</script>

<template>
  <div class="desktop-host" role="region" :aria-label="translate('desktop.host.title')">
    <span class="desktop-host__status" :data-running="managedRunning || externalReachable">
      <span class="desktop-host__dot" aria-hidden="true" />
      {{ statusLabel }}
    </span>

    <button
      v-if="canStart"
      class="desktop-host__action desktop-host__action--primary"
      type="button"
      :disabled="busy !== null"
      @click="onStart"
    >
      {{ busy === 'start' ? translate('desktop.host.starting') : translate('desktop.host.start') }}
    </button>
    <button
      v-else-if="canStop"
      class="desktop-host__action"
      type="button"
      :disabled="busy !== null"
      @click="onStop"
    >
      {{ busy === 'stop' ? translate('desktop.host.stopping') : translate('desktop.host.stop') }}
    </button>
    <span v-else-if="externalReachable" class="desktop-host__managed-note">
      {{ translate('desktop.host.stopDisabledExternal') }}
    </span>

    <span class="desktop-host__spacer" />

    <button class="desktop-host__link" type="button" @click="open('home')">
      {{ translate('desktop.host.openHome') }}
    </button>
    <button class="desktop-host__link" type="button" @click="open('logs')">
      {{ translate('desktop.host.openLogs') }}
    </button>
    <button class="desktop-host__link" type="button" @click="open('plugins')">
      {{ translate('desktop.host.openPlugins') }}
    </button>

    <p v-if="compatibilityWarning !== null" class="desktop-host__warning" role="alert">
      {{ compatibilityWarning }}
    </p>
    <p v-else-if="externalReachable" class="desktop-host__hint">
      {{ translate('desktop.host.externalHint') }}
    </p>
    <p v-else-if="!managedRunning && reachable === false" class="desktop-host__hint">
      {{ translate('desktop.host.offlineHint') }}
    </p>
    <p v-if="error !== null" class="desktop-host__error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.desktop-host {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--orbit-space-2);
  min-height: var(--orbit-layout-control-lg);
  padding: var(--orbit-space-2) var(--orbit-space-4);
  color: var(--orbit-color-text-secondary);
  background-color: var(--orbit-color-surface-secondary);
  border-bottom: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  font-size: var(--orbit-type-body-sm-size);
}

.desktop-host__status {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-2);
  color: var(--orbit-color-text-primary);
}

.desktop-host__dot {
  width: var(--orbit-space-2);
  height: var(--orbit-space-2);
  border-radius: var(--orbit-radius-full);
  background-color: var(--orbit-color-state-offline-dot);
}

.desktop-host__status[data-running='true'] .desktop-host__dot {
  background-color: var(--orbit-color-feedback-success-fg);
}

.desktop-host__action,
.desktop-host__link {
  height: var(--orbit-layout-control-sm);
  padding-inline: var(--orbit-space-2);
  color: var(--orbit-color-text-primary);
  background-color: transparent;
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-sm);
  cursor: pointer;
}

.desktop-host__action--primary {
  color: var(--orbit-color-text-on-accent);
  background-color: var(--orbit-color-accent-500);
}

.desktop-host__action:disabled {
  color: var(--orbit-color-text-disabled);
  cursor: progress;
}

.desktop-host__spacer {
  flex: 1;
}

.desktop-host__managed-note {
  color: var(--orbit-color-text-secondary);
}

.desktop-host__warning,
.desktop-host__hint,
.desktop-host__error {
  flex-basis: 100%;
  margin: 0;
}

.desktop-host__warning {
  color: var(--orbit-color-feedback-warning-fg);
}

.desktop-host__hint {
  color: var(--orbit-color-text-muted);
}

.desktop-host__error {
  color: var(--orbit-color-feedback-error-fg);
}
</style>
