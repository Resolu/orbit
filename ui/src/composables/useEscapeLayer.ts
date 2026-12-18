import { onUnmounted, watch, type WatchSource } from 'vue'

type EscapeHandler = (event: KeyboardEvent) => void

interface EscapeLayer {
  id: number
  handler: EscapeHandler
}

/**
 * KEYB-004 / A11Y-007: Escape closes exactly one overlay per press — the
 * topmost one. Every overlay registers itself here instead of listening for
 * Escape directly, which prevents a single key press from closing the tooltip,
 * the menu, the side panel and the dialog at once.
 */
const layers: EscapeLayer[] = []
let nextId = 1
let listening = false

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || layers.length === 0) return
  const top = layers[layers.length - 1]
  if (!top) return
  event.preventDefault()
  event.stopPropagation()
  top.handler(event)
}

function attach(): void {
  if (listening) return
  document.addEventListener('keydown', onKeydown, true)
  listening = true
}

function detach(): void {
  if (!listening) return
  document.removeEventListener('keydown', onKeydown, true)
  listening = false
}

function push(handler: EscapeHandler): number {
  const id = nextId++
  layers.push({ id, handler })
  attach()
  return id
}

function remove(id: number): void {
  const index = layers.findIndex((layer) => layer.id === id)
  if (index >= 0) layers.splice(index, 1)
  if (layers.length === 0) detach()
}

/** Register an Escape handler while `active` is true; returns an unregister function. */
export function useEscapeLayer(active: WatchSource<boolean>, handler: EscapeHandler): void {
  let layerId: number | null = null

  const close = () => {
    if (layerId !== null) {
      remove(layerId)
      layerId = null
    }
  }
  const open = () => {
    if (layerId === null) layerId = push(handler)
  }

  watch(active, (value) => (value ? open() : close()), { immediate: true })
  onUnmounted(close)
}

/** Number of currently registered overlays (used by keyboard cascade tests). */
export function escapeLayerCount(): number {
  return layers.length
}
