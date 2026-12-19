import { ref } from 'vue'

import { BREAKPOINTS } from '@/tokens/generated'

/**
 * Shared compact (< Regular) width flag (LAYOUT-BP-001).
 *
 * One module-level listener serves every consumer: the recursive descriptor
 * renderer can mount many `Columns` nodes and must not install one resize
 * listener per node. Imported by the plugin-view renderer for the responsive
 * column layout.
 */
const compact = ref(false)
let installed = false

function update(): void {
  compact.value = (globalThis.innerWidth ?? 0) < BREAKPOINTS.regularMin
}

function ensureListener(): void {
  if (installed || typeof globalThis.addEventListener !== 'function') return
  installed = true
  update()
  globalThis.addEventListener('resize', update)
}

export function useCompactViewport() {
  ensureListener()
  // Re-evaluate on each consumer setup: tests (and remounts) can change the
  // viewport without a resize event.
  update()
  return compact
}
