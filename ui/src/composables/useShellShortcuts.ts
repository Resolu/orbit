import { onMounted, onUnmounted } from 'vue'

import type { PaletteMode } from '@/types/navigation'

const SEQUENCE_TIMEOUT_MS = 1200

export interface ShellShortcutHandlers {
  openPalette(mode: PaletteMode): void
  openHelp(): void
  toggleSidebar(): void
  goTo(path: string): void
}

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName.toLowerCase()
  return (
    tag === 'input' ||
    tag === 'textarea' ||
    tag === 'select' ||
    target.isContentEditable ||
    target.closest('[contenteditable="true"]') !== null
  )
}

/**
 * KEYB-001..004 global bindings. Escape is intentionally absent: every
 * overlay registers on the shared `useEscapeLayer` stack so a press closes
 * exactly one level (A11Y-007).
 */
export function useShellShortcuts(handlers: ShellShortcutHandlers): void {
  let sequence: string | null = null
  let timer: ReturnType<typeof setTimeout> | null = null

  function resetSequence(): void {
    sequence = null
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function startSequence(): void {
    resetSequence()
    sequence = 'g'
    timer = setTimeout(resetSequence, SEQUENCE_TIMEOUT_MS)
  }

  function onKeydown(event: KeyboardEvent): void {
    if (event.defaultPrevented) return
    const modifier = event.metaKey || event.ctrlKey
    const key = event.key.toLowerCase()

    if (modifier && !event.altKey) {
      if (key === 'k') {
        event.preventDefault()
        resetSequence()
        handlers.openPalette('all')
        return
      }
      if (key === 'p') {
        event.preventDefault()
        resetSequence()
        handlers.openPalette('views')
        return
      }
      if (key === 'b') {
        event.preventDefault()
        resetSequence()
        handlers.toggleSidebar()
        return
      }
      return
    }

    if (event.altKey || isEditable(event.target)) {
      resetSequence()
      return
    }

    if (sequence === 'g') {
      const destinations: Record<string, string> = {
        d: '/dashboard',
        p: '/plugins',
        l: '/logs',
        n: '/notifications',
      }
      const destination = destinations[key]
      resetSequence()
      if (destination !== undefined) {
        event.preventDefault()
        handlers.goTo(destination)
      }
      return
    }

    if (key === 'g') {
      event.preventDefault()
      startSequence()
      return
    }

    if (event.key === '?' || (event.key === '/' && event.shiftKey)) {
      event.preventDefault()
      handlers.openHelp()
    }
  }

  onMounted(() => document.addEventListener('keydown', onKeydown))
  onUnmounted(() => {
    document.removeEventListener('keydown', onKeydown)
    resetSequence()
  })
}
