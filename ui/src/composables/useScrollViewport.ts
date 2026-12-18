import { onMounted, onUnmounted, ref, type Ref } from 'vue'

/**
 * Track the scroll position and measured height of a scroll container.
 * Falls back to an injected height when the DOM does not perform layout
 * (jsdom in unit tests, embedded hosts).
 */
export function useScrollViewport(element: Ref<HTMLElement | null>, fallbackHeight = 0) {
  const scrollTop = ref(0)
  const viewportHeight = ref(fallbackHeight)
  let observer: ResizeObserver | null = null

  function measure(): void {
    const node = element.value
    if (!node) return
    const height = node.clientHeight
    viewportHeight.value = height > 0 ? height : fallbackHeight
  }

  function onScroll(): void {
    const node = element.value
    if (node) scrollTop.value = node.scrollTop
  }

  onMounted(() => {
    measure()
    const node = element.value
    node?.addEventListener('scroll', onScroll, { passive: true })
    if (node && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(measure)
      observer.observe(node)
    }
  })

  onUnmounted(() => {
    element.value?.removeEventListener('scroll', onScroll)
    observer?.disconnect()
  })

  return { scrollTop, viewportHeight, measure, onScroll }
}
