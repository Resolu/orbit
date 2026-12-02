<script setup lang="ts">
import { ref } from 'vue'

/** LAYOUT-017 / COLOR-005: independent scroll zone with continuation fade masks. */
const element = ref<HTMLElement | null>(null)
const fadeTop = ref(false)
const fadeBottom = ref(false)

function updateFades(): void {
  const node = element.value
  if (!node) return
  fadeTop.value = node.scrollTop > 0
  fadeBottom.value = node.scrollTop + node.clientHeight < node.scrollHeight
}

/** LAYOUT-014: the shell persists and restores this scroll offset per route. */
defineExpose({
  getScrollTop: () => element.value?.scrollTop ?? 0,
  setScrollTop: (value: number) => {
    if (element.value) element.value.scrollTop = value
  },
})
</script>

<template>
  <div
    ref="element"
    class="fade-scroll-area"
    :data-fade-top="fadeTop"
    :data-fade-bottom="fadeBottom"
    @scroll.passive="updateFades"
  >
    <slot />
  </div>
</template>

<style scoped>
.fade-scroll-area {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.fade-scroll-area::before,
.fade-scroll-area::after {
  position: sticky;
  display: block;
  height: var(--orbit-space-4);
  content: '';
  pointer-events: none;
  z-index: var(--orbit-z-sticky);
}

.fade-scroll-area::before {
  top: 0;
  margin-bottom: calc(-1 * var(--orbit-space-4));
  background: linear-gradient(to bottom, var(--orbit-color-background-primary), transparent);
  opacity: v-bind('fadeTop ? 1 : 0');
}

.fade-scroll-area::after {
  bottom: 0;
  margin-top: calc(-1 * var(--orbit-space-4));
  background: linear-gradient(to top, var(--orbit-color-background-primary), transparent);
  opacity: v-bind('fadeBottom ? 1 : 0');
}
</style>
