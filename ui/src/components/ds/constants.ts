/**
 * Documented behaviour values that have no design token yet.
 *
 * They come from the component specifications (TOAST-002, TIP-001,
 * COMP-SEARCH-001, LOG-005, STREAM-002, LAYOUT-013). They are kept in one
 * place and reported as token candidates (TOKEN-002) instead of being
 * sprinkled across component files.
 */
export const DS_BEHAVIOUR = {
  /** TIP-001 / COMP-SEARCH-001. Candidate: `animation.delay.tooltip` (300 ms). */
  tooltipDelayMs: 300,
  /** COMP-SEARCH-001 / LOG-004. Candidate: `debounce.search.ms` (300 ms). */
  searchDebounceMs: 300,
  /** STREAM-002. Candidate: `stream.render.batch.ms` (100 ms). */
  streamBatchMs: 100,
  /** TOAST-002. Candidate: `toast.duration.ms` (5 s). */
  toastDurationMs: 5000,
  /** TOAST-002 / ERR-005. Candidate: `toast.error.duration.ms` (8 s). */
  toastErrorDurationMs: 8000,
  /** CODE-002. Candidate: `feedback.copied.ms` (1.5 s). */
  copiedFeedbackMs: 1500,
  /** DATA-001. Candidate: `data.virtualize.threshold` (200 rows). */
  tableVirtualizeThreshold: 200,
  /** DATA-008, same threshold as tables. */
  listVirtualizeThreshold: 200,
  /** LOG-005 / STREAM-002. Candidate: `log.virtualize.threshold` (500 lines). */
  logVirtualizeThreshold: 500,
  /** DATA-006 / LOG-005. Candidate: `log.retention.maxLines` (10 000). */
  logMaxLines: 10_000,
  /** DATA-001. Visible rows are mounted with a 10-row margin. */
  virtualOverscan: 10,
  /** LAYOUT-013. Keyboard resize step, equal to `space.4` (16 px). */
  sidePanelKeyboardStep: 16,
  /** TOAST-001. Quota of simultaneous toasts. */
  toastQuota: 3,
} as const

/** Local fallback used when a container has not been measured yet (E2E/jsdom). */
export const FALLBACK_VIEWPORT_HEIGHT = 320
