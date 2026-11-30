import { onMounted, onUnmounted, ref } from 'vue'

export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'

/**
 * Track prefers-reduced-motion (A11Y-014, ANIM-002). The value is mirrored on
 * the shell as `data-reduced-motion` so the same static rules apply even when
 * CSS media queries cannot be evaluated (embedded hosts, tests).
 */
export function useReducedMotion() {
  const reduced = ref(globalThis.matchMedia?.(REDUCED_MOTION_QUERY).matches ?? false)
  let media: MediaQueryList | null = null

  const update = (event: MediaQueryListEvent | MediaQueryList) => {
    reduced.value = event.matches
  }

  onMounted(() => {
    if (!globalThis.matchMedia) return
    media = globalThis.matchMedia(REDUCED_MOTION_QUERY)
    reduced.value = media.matches
    media.addEventListener?.('change', update)
  })
  onUnmounted(() => media?.removeEventListener?.('change', update))

  return reduced
}
