/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the Core administration API (default `/api/core`). */
  readonly VITE_API_BASE_URL?: string
  /**
   * Delivery mode of the same bundle (13-02): `web` (default when unset) or
   * `desktop`. The desktop build also detects the Tauri bridge at runtime;
   * this variable only makes the mode explicit for a build or a test.
   */
  readonly VITE_APP_MODE?: 'web' | 'desktop'
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

/** Minimal surface of the Tauri 2 IPC bridge used by the shared frontend. */
interface TauriInternals {
  invoke<T>(command: string, args?: Record<string, unknown>): Promise<T>
}

interface Window {
  /** Set by the Tauri 2 webview; absent in a browser (13-02). */
  __TAURI_INTERNALS__?: TauriInternals
}
