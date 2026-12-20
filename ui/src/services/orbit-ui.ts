import { FUNCTIONAL_STATES } from '@/components/ds/types'
import type { FeedbackLevel } from '@/components/ds/types'
import { ICON_REGISTRY, STANDARD_ICON_ALIASES } from '@/icons/registry'

/**
 * orbit.ui — Host API exposed to plugin views (PLUGIN-API-001..006).
 *
 * The contract is frozen at 1.1.0 (component-api.md §1; 1.1.0 adds the web
 * view declaration of 15-02, additive): tokens, components,
 * icons, notify, dialogs, navigation, status and theme, all read-only. This
 * module is the only surface a plugin view may use to reach Host services —
 * the view descriptor itself never touches the DOM, styles or Host modules
 * (PLUGIN-ISO-001/006). Superpositions (toasts, confirmations) go through
 * these services so they inherit the Host z-layers (PLUGIN-ISO-005).
 */

export const ORBIT_UI_VERSION = '1.1.0'

/** Canonical error for a service that is not available in this Host (closed failure). */
export class CapabilityUnavailableError extends Error {
  readonly code = 'CAPABILITY_UNAVAILABLE'
  readonly capability: string

  constructor(capability: string, reason: string) {
    super(`orbit.ui.${capability} unavailable: ${reason}`)
    this.name = 'CapabilityUnavailableError'
    this.capability = capability
  }
}

export type OrbitUiToastLevel = FeedbackLevel

export interface OrbitUiToastInput {
  level: OrbitUiToastLevel
  message: string
  title?: string
  durationMs?: number
}

export interface OrbitUiConfirmInput {
  title: string
  description?: string
  confirmLabel: string
  cancelLabel?: string
  danger?: boolean
}

/** Host-side confirmation handler, registered by the view host component (PLUGIN-API-006). */
export type ConfirmHandler = (input: OrbitUiConfirmInput) => Promise<boolean>

export interface OrbitUiThemeSnapshot {
  density: string
  theme: string | null
}

export type ThemeListener = (snapshot: OrbitUiThemeSnapshot) => void

export interface OrbitUiApi {
  readonly version: string
  readonly tokens: {
    /** Resolve a semantic token by dotted name (e.g. `color.surface.primary`); null when unknown. */
    get(name: string): string | null
    names(): readonly string[]
  }
  readonly components: {
    has(name: string): boolean
    names(): readonly string[]
  }
  readonly icons: {
    has(name: string): boolean
    names(): readonly string[]
  }
  readonly notify: {
    toast(input: OrbitUiToastInput): number
    /** Closed failure until UI-EVOL-02 lands (spec §5.3): the Host fails closed, nothing is invoked. */
    request(input: Record<string, never>): never
  }
  readonly dialogs: {
    confirm(input: OrbitUiConfirmInput): Promise<boolean>
  }
  readonly navigation: {
    current(): string
    navigate(path: string): void
  }
  readonly status: {
    states(): readonly string[]
  }
  readonly theme: {
    snapshot(): OrbitUiThemeSnapshot
    subscribe(listener: ThemeListener): () => void
  }
}

export interface OrbitUiOptions {
  /** Show a toast through the Host queue (TOAST-001..005). */
  showToast(input: OrbitUiToastInput): number
  /** Current shell path (router store). */
  currentPath(): string
  /** Navigate to a registered Host route. */
  navigate(path: string): void
  /** Confirmation handler; absent until a view host registers one. */
  confirmHandler?: ConfirmHandler
  /** Root element used to read resolved token values (defaults to document.documentElement). */
  tokenRoot?: Element
}

function toCssVariable(name: string): string {
  return `--orbit-${name.trim().toLowerCase().replaceAll('.', '-')}`
}

/** Default catalogue: the Ds* component names accepted in `orbit.view/1` nodes. */
export const VIEW_COMPONENT_NAMES: readonly string[] = [
  'button',
  'icon-button',
  'card',
  'panel',
  'metric-card',
  'badge',
  'status-indicator',
  'table',
  'data-list',
  'key-value-list',
  'field',
  'text-input',
  'select',
  'checkbox',
  'toggle',
  'progress',
  'skeleton-loader',
  'empty-state',
  'error-state',
  'alert',
  'code-block',
  'timeline',
] as const

/**
 * Build the frozen orbit.ui object for one plugin view. Every method is
 * read-only with regard to Host state: the plugin can read tokens, raise
 * toasts, ask for confirmations and navigate — nothing else.
 */
export function createOrbitUi(options: OrbitUiOptions): OrbitUiApi {
  const componentCatalog = new Set<string>(VIEW_COMPONENT_NAMES)
  const iconCatalog = new Set<string>(Object.keys(ICON_REGISTRY))

  function tokenRoot(): Element {
    return options.tokenRoot ?? document.documentElement
  }

  return {
    version: ORBIT_UI_VERSION,
    tokens: {
      get(name: string): string | null {
        if (!/^[a-z0-9]+(?:[.-][a-z0-9]+)*$/i.test(name)) return null
        const value = getComputedStyle(tokenRoot()).getPropertyValue(toCssVariable(name))
        return value.trim().length > 0 ? value.trim() : null
      },
      names(): readonly string[] {
        return Object.freeze([
          'color.surface.primary',
          'color.surface.raised',
          'color.text.primary',
          'color.text.muted',
          'color.border.subtle',
          'color.accent.primary',
          'space.2',
          'space.3',
          'space.4',
          'radius.md',
          'radius.lg',
        ])
      },
    },
    components: {
      has(name: string): boolean {
        return componentCatalog.has(name)
      },
      names(): readonly string[] {
        return Object.freeze([...componentCatalog])
      },
    },
    icons: {
      has(name: string): boolean {
        return (
          typeof name === 'string' &&
          name.length > 0 &&
          (name in ICON_REGISTRY || name in STANDARD_ICON_ALIASES)
        )
      },
      names(): readonly string[] {
        return Object.freeze([...iconCatalog])
      },
    },
    notify: {
      toast(input: OrbitUiToastInput): number {
        return options.showToast(input)
      },
      request(): never {
        throw new CapabilityUnavailableError(
          'notify.request',
          'UI-EVOL-02 (action requests) is not available in this Host',
        )
      },
    },
    dialogs: {
      async confirm(input: OrbitUiConfirmInput): Promise<boolean> {
        const handler = options.confirmHandler
        if (!handler) {
          throw new CapabilityUnavailableError(
            'dialogs.confirm',
            'no confirmation handler registered by the view host',
          )
        }
        return handler(input)
      },
    },
    navigation: {
      current(): string {
        return options.currentPath()
      },
      navigate(path: string): void {
        options.navigate(path)
      },
    },
    status: {
      states(): readonly string[] {
        return Object.freeze([...FUNCTIONAL_STATES])
      },
    },
    theme: {
      snapshot(): OrbitUiThemeSnapshot {
        const root = tokenRoot()
        return {
          density: root.getAttribute('data-density') ?? 'default',
          theme: root.getAttribute('data-theme'),
        }
      },
      subscribe(listener: ThemeListener): () => void {
        if (typeof MutationObserver === 'undefined') return () => undefined
        const observer = new MutationObserver(() => listener(themeSnapshotOf(tokenRoot())))
        observer.observe(tokenRoot(), {
          attributes: true,
          attributeFilter: ['data-density', 'data-theme'],
        })
        return () => observer.disconnect()
      },
    },
  }
}

function themeSnapshotOf(root: Element): OrbitUiThemeSnapshot {
  return {
    density: root.getAttribute('data-density') ?? 'default',
    theme: root.getAttribute('data-theme'),
  }
}
