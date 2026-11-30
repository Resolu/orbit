import { computed, onMounted, onUnmounted, ref } from 'vue'

import { BREAKPOINTS } from '@/tokens/generated'
import type { WidthRegime } from '@/types/shell'

/** Both window minima come from tokens.json (LAYOUT-018). */
export const MIN_WINDOW_HEIGHT = BREAKPOINTS.minHeight

/** Track viewport size and derive the three supported width regimes (LAYOUT-BP-001). */
export function useViewport() {
  const width = ref(globalThis.innerWidth ?? 0)
  const height = ref(globalThis.innerHeight ?? 0)

  const update = () => {
    width.value = globalThis.innerWidth
    height.value = globalThis.innerHeight
  }
  onMounted(() => globalThis.addEventListener('resize', update))
  onUnmounted(() => globalThis.removeEventListener('resize', update))

  const regime = computed<WidthRegime>(() => {
    if (width.value < BREAKPOINTS.regularMin) return 'compact'
    if (width.value >= BREAKPOINTS.wideMin) return 'wide'
    return 'regular'
  })
  const isBelowMinimum = computed(
    () => width.value < BREAKPOINTS.minWidth || height.value < MIN_WINDOW_HEIGHT,
  )

  return { width, height, regime, isBelowMinimum, update }
}
