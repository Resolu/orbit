<script setup lang="ts">
import { onMounted, watch } from 'vue'

import EnlargePrompt from '@/components/EnlargePrompt.vue'
import FadeScrollArea from '@/components/FadeScrollArea.vue'
import GlobalHeader from '@/components/GlobalHeader.vue'
import ShellStateNotice from '@/components/ShellStateNotice.vue'
import SidebarFrame from '@/components/SidebarFrame.vue'
import TransverseBanner from '@/components/TransverseBanner.vue'
import { useReducedMotion } from '@/composables/useReducedMotion'
import { useViewport } from '@/composables/useViewport'
import { translate } from '@/i18n'
import { useShellStore } from '@/stores/shell'

const props = withDefaults(
  defineProps<{
    /** Injectable for tests; production uses the browser fetch against the dev proxy. */
    fetchImpl?: typeof fetch
    activatingPlugins?: number
  }>(),
  { activatingPlugins: 0 },
)

const store = useShellStore()
const viewport = useViewport()
const reducedMotion = useReducedMotion()
const healthFetch = () => props.fetchImpl ?? globalThis.fetch

watch(
  () => viewport.regime.value,
  (regime) => store.applyRegime(regime),
  { immediate: true },
)
watch(
  () => props.activatingPlugins,
  (count) => {
    store.activatingPlugins = count
  },
  { immediate: true },
)

onMounted(() => {
  void store.refreshHealth(healthFetch())
})
</script>

<template>
  <EnlargePrompt v-if="viewport.isBelowMinimum.value" />

  <div
    v-else
    class="orbit-shell"
    :data-density="store.density"
    :data-regime="viewport.regime.value"
    :data-shell-state="store.shellState"
    :data-sidebar-collapsed="store.sidebarCollapsed"
    :data-banner="store.banner ?? 'none'"
    :data-reduced-motion="reducedMotion"
  >
    <GlobalHeader :health="store.health">
      <template #breadcrumb><slot name="breadcrumb" /></template>
      <template #activities><slot name="activities" /></template>
      <template #notifications><slot name="notifications" /></template>
    </GlobalHeader>

    <TransverseBanner :kind="store.banner" :count="store.activatingPlugins" />

    <div class="orbit-shell__body">
      <SidebarFrame :collapsed="store.sidebarCollapsed" @toggle="store.setSidebarCollapsed($event)">
        <template #navigation><slot name="navigation" /></template>
      </SidebarFrame>

      <main class="orbit-shell__main" :aria-label="translate('main.label')">
        <FadeScrollArea>
          <ShellStateNotice :state="store.shellState" @retry="store.refreshHealth(healthFetch())" />
          <slot name="content" />
        </FadeScrollArea>
      </main>
    </div>
  </div>
</template>

<style scoped>
.orbit-shell {
  display: grid;
  grid-template-rows: var(--orbit-layout-header-height) auto minmax(0, 1fr);
  width: 100%;
  height: 100%;
  overflow: hidden;
  background-color: var(--orbit-color-background-primary);
}

.orbit-shell__body {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
}

.orbit-shell__main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
</style>
