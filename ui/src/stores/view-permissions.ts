/**
 * View-permission evaluator (prompt 05-04 task 8 — UI-EVOL-03 VALIDATED,
 * CUI-317/CUI-318, CUI-1701/1702).
 *
 * A plugin view may declare `ui.navigation[].permission` (manifest,
 * arch. 05 §2). The UI **masks** the entries whose permission is not
 * satisfied; the Core **revalidates at every navigation** — the display is
 * only a reflection (CUI-317), never a frontier (CUI-1701).
 *
 * The satisfaction is evaluated Core-side, through the no-cache
 * consultation of the PermissionManager (`GET /api/core/permissions/check`,
 * principal `user` in v1 mono-utilisateur — OQ-05/UI-DEC-V10). Results are
 * cached per permission reference and invalidated on every
 * `core.grant.changed` event (a grant/revoke can flip a view).
 *
 * Fail-open on evaluation errors: an unreachable Core leaves the entries
 * visible for display purposes — the Core still refuses anything the
 * permission forbids (CUI-1701); an unknown permission (not yet evaluated)
 * is also visible, like CUI-318's fallback (no field → visible when the
 * plugin is active).
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { CoreAdminApiClient } from '@/services/core-api'

/** The v1 local principal (DEC-V23, UI-DEC-V10: no login screen). */
export const USER_PRINCIPAL = 'user'

/** Minimal view shape consumed here (PluginView / PluginViewRegistration). */
export interface PermissionBearingView {
  permission: string | null
}

export interface ViewPermissionsApi {
  checkPermission(consumer: string, capability: string): Promise<{ allowed: boolean }>
}

function defaultApi(): ViewPermissionsApi {
  const client = new CoreAdminApiClient({ tokenProvider: () => null })
  return client
}

export const useViewPermissionsStore = defineStore('view-permissions', () => {
  /** permission reference → Core answer (`allowed`), cached per session. */
  const satisfied = ref<Record<string, boolean>>({})
  const evaluating = ref(false)
  let api: ViewPermissionsApi = defaultApi()
  const inFlight = new Map<string, Promise<boolean>>()

  function configure(client: ViewPermissionsApi): void {
    api = client
  }

  async function evaluatePermission(permission: string): Promise<boolean> {
    const cached = satisfied.value[permission]
    if (cached !== undefined) return cached
    const running = inFlight.get(permission)
    if (running !== undefined) return running
    const evaluation = (async () => {
      try {
        const answer = await api.checkPermission(USER_PRINCIPAL, permission)
        satisfied.value = { ...satisfied.value, [permission]: answer.allowed }
        return answer.allowed
      } catch {
        // Fail-open for the *display* only (CUI-1701: the Core still
        // applies the permission on every real navigation).
        return true
      } finally {
        inFlight.delete(permission)
      }
    })()
    inFlight.set(permission, evaluation)
    return evaluation
  }

  /** Evaluate every distinct declared permission of the given views. */
  async function evaluateViews(views: readonly PermissionBearingView[]): Promise<void> {
    const permissions = new Set(
      views.flatMap((view) => (view.permission === null ? [] : [view.permission])),
    )
    const missing = [...permissions].filter((permission) => satisfied.value[permission] === undefined)
    if (missing.length === 0) return
    evaluating.value = true
    try {
      await Promise.all(missing.map((permission) => evaluatePermission(permission)))
    } finally {
      evaluating.value = false
    }
  }

  /**
   * CUI-318 fallback: no declared permission → visible as soon as the
   * plugin is active (the caller owns the plugin-state check).
   */
  function isViewVisible(view: PermissionBearingView): boolean {
    if (view.permission === null) return true
    return satisfied.value[view.permission] ?? true
  }

  /** CUI-309: the search never bypasses the permissions (display filter). */
  function isPermissionSatisfied(permission: string | null): boolean {
    if (permission === null) return true
    return satisfied.value[permission] ?? true
  }

  /** A grant changed: every cached answer may be stale (CUI-308 spirit). */
  function invalidate(): void {
    satisfied.value = {}
  }

  return {
    satisfied,
    evaluating,
    configure,
    evaluatePermission,
    evaluateViews,
    isViewVisible,
    isPermissionSatisfied,
    invalidate,
  }
})
