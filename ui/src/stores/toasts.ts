import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { DS_BEHAVIOUR } from '@/components/ds/constants'
import type { FeedbackLevel } from '@/components/ds/types'
import {
  readUiPreferences,
  toastLevelRank,
  toastMinLevelRank,
} from '@/services/ui-preferences'

export interface ToastInput {
  level: FeedbackLevel
  message: string
  title?: string
  /** Critical errors stay until the user closes them (A11Y-015). */
  critical?: boolean
  /** Override the default 5 s / 8 s duration (testing and special cases). */
  durationMs?: number
}

export interface Toast extends Required<Pick<ToastInput, 'level' | 'message'>> {
  id: number
  title?: string
  critical: boolean
  durationMs: number | null
  remainingMs: number | null
  paused: boolean
}

const MAX_TOASTS = DS_BEHAVIOUR.toastQuota
const ERROR_DURATION = DS_BEHAVIOUR.toastErrorDurationMs

/**
 * TOAST-001..005 — a single in-memory queue shared by every component.
 * Errors get at least 8 s, critical errors persist, hovering pauses the
 * countdown, and the queue keeps at most three toasts (the oldest non-critical
 * one is replaced).
 */
export const useToastStore = defineStore('toasts', () => {
  const toasts = ref<Toast[]>([])
  const timers = new Map<number, ReturnType<typeof setTimeout>>()
  let nextId = 1

  const count = computed(() => toasts.value.length)

  function clearTimer(id: number): void {
    const timer = timers.get(id)
    if (timer !== undefined) {
      clearTimeout(timer)
      timers.delete(id)
    }
  }

  function dismiss(id: number): void {
    clearTimer(id)
    toasts.value = toasts.value.filter((toast) => toast.id !== id)
  }

  function schedule(id: number, durationMs: number | null): void {
    clearTimer(id)
    const toast = toasts.value.find((entry) => entry.id === id)
    if (!toast) return
    toast.durationMs = durationMs
    toast.remainingMs = durationMs
    if (durationMs === null || durationMs <= 0) return
    timers.set(
      id,
      setTimeout(() => dismiss(id), durationMs),
    )
  }

  function makeRoom(level: FeedbackLevel, critical: boolean): void {
    while (toasts.value.length >= MAX_TOASTS) {
      const replaceable = toasts.value.find((toast) => !toast.critical)
      if (!replaceable) {
        // Only critical toasts remain: never silently drop an error. A new
        // critical toast is still displayed; a non-critical one is rejected.
        if (!critical) return
        const oldest = toasts.value[0]
        if (!oldest) return
        dismiss(oldest.id)
        continue
      }
      dismiss(replaceable.id)
    }
    void level
  }

  function show(input: ToastInput): number {
    const critical = input.critical ?? false
    // Prompt 04-11 (ui 14 §2): the Interface preferences filter and time the
    // non-critical toasts. Critical errors always pass (A11Y-015).
    const preferences = readUiPreferences()
    if (!critical) {
      if (!preferences.toastsEnabled) return 0
      if (toastLevelRank(input.level) < toastMinLevelRank(preferences.toastMinLevel)) return 0
    }
    makeRoom(input.level, critical)

    const preferredDuration = preferences.toastDurationSeconds * 1000
    const durationMs =
      input.durationMs !== undefined
        ? input.durationMs
        : critical
          ? null
          : input.level === 'error'
            ? Math.max(ERROR_DURATION, preferredDuration)
            : preferredDuration

    const toast: Toast = {
      id: nextId++,
      level: input.level,
      message: input.message,
      critical,
      durationMs,
      remainingMs: durationMs,
      paused: false,
      ...(input.title !== undefined ? { title: input.title } : {}),
    }
    toasts.value = [...toasts.value, toast]
    schedule(toast.id, durationMs)
    return toast.id
  }

  function pause(id: number): void {
    const toast = toasts.value.find((entry) => entry.id === id)
    if (!toast || toast.remainingMs === null || toast.paused) return
    clearTimer(id)
    toast.paused = true
  }

  function resume(id: number): void {
    const toast = toasts.value.find((entry) => entry.id === id)
    if (!toast || !toast.paused || toast.remainingMs === null) return
    toast.paused = false
    schedule(id, toast.remainingMs)
  }

  function clear(): void {
    for (const id of timers.keys()) clearTimer(id)
    toasts.value = []
  }

  return { toasts, count, show, dismiss, pause, resume, clear }
})
