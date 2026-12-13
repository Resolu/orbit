<script setup lang="ts">
/**
 * Replacement screen for an unreachable notification target
 * (prompt 09-03, ui 13 §8.1, CUI-1317).
 *
 * Four causes: plugin disabled, plugin uninstalled, target page missing,
 * insufficient permission. The notification stays readable and the screen
 * always offers a working way back (dashboard or plugin detail).
 */
import { computed, ref } from 'vue'

import DsAlert from '@/components/ds/feedback/DsAlert.vue'
import DsButton from '@/components/ds/buttons/DsButton.vue'
import { translate } from '@/i18n'
import { CoreAdminApiClient } from '@/services/core-api'
import { useNavigationStore } from '@/stores/navigation'
import { useRouterStore } from '@/stores/router'
import type { TargetResolution } from '@/services/notifications'

const props = defineProps<{ resolution: TargetResolution }>()
const emit = defineEmits<{ back: []; resolved: [] }>()

const router = useRouterStore()
const navigation = useNavigationStore()
const activating = ref(false)
const activateError = ref<string | null>(null)

const reference = computed(() => props.resolution.reference)
const pluginId = computed(() => reference.value.plugin_id)
const pluginLabel = computed(() => navigation.pluginLabel(pluginId.value))

const title = computed(() => {
  switch (props.resolution.status) {
    case 'disabled':
      return translate('notifications.target.disabled.title')
    case 'removed':
      return translate('notifications.target.removed.title')
    case 'forbidden':
      return translate('notifications.target.forbidden.title')
    default:
      return translate('notifications.target.missing.title')
  }
})

const description = computed(() => {
  switch (props.resolution.status) {
    case 'disabled':
      return translate('notifications.target.disabled.description')
    case 'removed':
      return translate('notifications.target.removed.description')
    case 'forbidden':
      return translate('notifications.target.forbidden.description')
    default:
      return translate('notifications.target.missing.description')
  }
})

const rootRoute = computed<string | null>(() => {
  const views = navigation.views.filter((view) => view.pluginId === pluginId.value)
  return views[0]?.route ?? null
})

async function activate(): Promise<void> {
  activating.value = true
  activateError.value = null
  try {
    const client = new CoreAdminApiClient({ tokenProvider: () => null })
    await client.activate(pluginId.value)
    navigation.setPluginState(pluginId.value, 'active')
    emit('resolved')
    emit('back')
  } catch (error) {
    activateError.value = error instanceof Error ? error.message : String(error)
  } finally {
    activating.value = false
  }
}

function goDashboard(): void {
  router.navigate('/dashboard')
  emit('back')
}

function goPluginDetail(): void {
  router.navigate(`/plugins/${encodeURIComponent(pluginId.value)}`)
  emit('back')
}

function goRootView(): void {
  if (rootRoute.value !== null) router.navigate(rootRoute.value)
  emit('back')
}
</script>

<template>
  <section class="target-screen" data-testid="notification-target-screen" :data-target-status="props.resolution.status">
    <DsAlert level="warning" :title="title" :description="description" />
    <p class="target-screen__meta">
      {{ pluginLabel }} · <code>{{ reference.view_id }}</code>
    </p>

    <DsAlert
      v-if="activateError"
      level="error"
      :title="translate('notifications.target.disabled.action')"
      :description="activateError"
    />

    <div class="target-screen__actions">
      <DsButton
        v-if="props.resolution.status === 'disabled'"
        variant="primary"
        size="sm"
        :loading="activating"
        @click="activate"
      >
        {{ translate('notifications.target.disabled.action') }}
      </DsButton>
      <DsButton
        v-if="props.resolution.status === 'missing' && rootRoute"
        variant="primary"
        size="sm"
        @click="goRootView"
      >
        {{ translate('notifications.target.missing.action') }}
      </DsButton>
      <DsButton
        v-if="props.resolution.status === 'removed'"
        variant="secondary"
        size="sm"
        @click="goPluginDetail"
      >
        {{ translate('notifications.target.removed.action') }}
      </DsButton>
      <DsButton
        v-if="props.resolution.status === 'disabled' || props.resolution.status === 'missing'"
        variant="secondary"
        size="sm"
        @click="goPluginDetail"
      >
        {{ translate('notifications.target.pluginDetail') }}
      </DsButton>
      <DsButton variant="ghost" size="sm" @click="goDashboard">
        {{ translate('notifications.target.dashboard') }}
      </DsButton>
      <DsButton variant="ghost" size="sm" @click="emit('back')">
        {{ translate('notifications.target.back') }}
      </DsButton>
    </div>
  </section>
</template>

<style scoped>
.target-screen {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-3);
  padding: var(--orbit-space-3);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
  background-color: var(--orbit-color-surface-secondary);
}
.target-screen__meta {
  margin: 0;
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
.target-screen__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-2);
}
@media (max-width: 1279px) {
  .target-screen__actions {
    flex-direction: column;
  }
}
</style>
