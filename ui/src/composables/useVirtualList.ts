import { computed, type Ref } from 'vue'

import { DS_BEHAVIOUR } from '@/components/ds/constants'

export interface VirtualListOptions {
  itemCount: Ref<number>
  rowHeight: Ref<number>
  viewportHeight: Ref<number>
  scrollTop: Ref<number>
  threshold: number
  overscan?: number
  enabled?: Ref<boolean>
}

/**
 * DATA-001 / DATA-008: fixed-height windowing. Only visible rows plus a
 * 10-row margin are mounted; the total height of the list is preserved so the
 * scrollbar never jumps.
 */
export function useVirtualList(options: VirtualListOptions) {
  const overscan = options.overscan ?? DS_BEHAVIOUR.virtualOverscan

  const active = computed(
    () => (options.enabled?.value ?? true) && options.itemCount.value > options.threshold,
  )
  const start = computed(() =>
    active.value
      ? Math.max(0, Math.floor(options.scrollTop.value / options.rowHeight.value) - overscan)
      : 0,
  )
  const end = computed(() =>
    active.value
      ? Math.min(
          options.itemCount.value,
          Math.ceil(
            (options.scrollTop.value +
              Math.max(options.viewportHeight.value, options.rowHeight.value)) /
              options.rowHeight.value,
          ) + overscan,
        )
      : options.itemCount.value,
  )
  const offsetY = computed(() => start.value * options.rowHeight.value)
  const totalHeight = computed(() => options.itemCount.value * options.rowHeight.value)

  return { active, start, end, offsetY, totalHeight }
}
