<script setup lang="ts">
/**
 * Desktop host bar (13-02).
 *
 * Rendered by the shell only inside the Tauri desktop client. It exposes the
 * strictly host-level capabilities of technology/05 §4: start/stop the local
 * Core (sidecar, DEC-T11) and open the Orbit home, logs or plugins directory.
 * Every action on a *running* Core still goes through the common API; the bar
 * only observes the process and checks version compatibility through
 * `GET /api/core/version`.
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { translate } from '@/i18n'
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
const busy = ref<'start' | 'stop' | null>(null)
const error = ref<string | null>(null)
const compatibility = ref<CoreVersionReport | null>(null)

let timer: ReturnType<typeof setInterval> | null = null

const running = computed(() => status.value?.running ?? false)
const statusLabel = computed(() => {
  if (status.value === null) return translate('desktop.host.unknown')
  if (status.value.running) {
    return translate('desktop.host.running', { pid: status.value.pid ?? '?' })
  }
  return translate('desktop.host.stopped')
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

function applyStatus(next: CoreStatus): void {
  const wasRunning = running.value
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
    applyStatus(await coreStatus())
  } catch {
    status.value = null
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
    <span class="desktop-host__status" :data-running="running">
      <span class="desktop-host__dot" aria-hidden="true" />
      {{ statusLabel }}
    </span>

    <button
      v-if="!running"
      class="desktop-host__action desktop-host__action--primary"
      type="button"
      :disabled="busy !== null"
      @click="onStart"
    >
      {{ busy === 'start' ? translate('desktop.host.starting') : translate('desktop.host.start') }}
    </button>
    <button
      v-else
      class="desktop-host__action"
      type="button"
      :disabled="busy !== null"
      @click="onStop"
    >
      {{ busy === 'stop' ? translate('desktop.host.stopping') : translate('desktop.host.stop') }}
    </button>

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
    <p v-else-if="!running" class="desktop-host__hint">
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

.desktop-host__warning {
  flex-basis: 100%;
  margin: 0;
  color: var(--orbit-color-feedback-warning-fg);
}

.desktop-host__hint {
  flex-basis: 100%;
  margin: 0;
  color: var(--orbit-color-text-muted);
}

.desktop-host__error {
  flex-basis: 100%;
  margin: 0;
  color: var(--orbit-color-feedback-error-fg);
}
</style>
