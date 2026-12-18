<script setup lang="ts">
/**
 * DsRefDisplay — Shared Component "Ref Display" (UI-EVOL-04,
 * design-system/components/shared.md §1, SHARED-001/002).
 *
 * Standard display of a technical reference (`tool:core.http-request@1`,
 * `gr_01H…`, `plugin:ci-monitor`, a route): `mono` (TYPO-001), end
 * truncation on overflow (TYPO-007 — the discriminating `name@major` sits
 * at the end), full reference in a hover/focus tooltip (TIP-001) and a copy
 * action revealed on hover/focus (CUI-107 — technical identifiers are mono
 * and copyable). Variants: `inline` (default) / `block` (dedicated line);
 * optional internal link rendering (CUI-106 cross-links).
 */
import { computed, ref, useId } from 'vue'

import DsTooltip from '@/components/ds/data/DsTooltip.vue'
import { DS_BEHAVIOUR } from '@/components/ds/constants'
import { translate } from '@/i18n'
import { copyText } from '@/services/clipboard'

const props = withDefaults(
  defineProps<{
    /** The full reference; end-truncated when it overflows. */
    value: string
    /** `inline` (default) or `block` (dedicated line). */
    variant?: 'inline' | 'block'
    /** Render as an internal link to this path (CUI-106) instead of text. */
    link?: string | null
    /** Accessible name of the copy action (A11Y-009). */
    copyLabel?: string
  }>(),
  { variant: 'inline', link: null, copyLabel: '' },
)

const emit = defineEmits<{ navigate: [path: string] }>()

const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | null = null
const rootId = useId()

const copyAriaLabel = computed(() => props.copyLabel || translate('ds.common.copy'))

async function copy(): Promise<void> {
  const done = await copyText(props.value)
  if (!done) return
  copied.value = true
  if (copiedTimer !== null) clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => {
    copied.value = false
    copiedTimer = null
  }, DS_BEHAVIOUR.tooltipDelayMs * 2)
}

function navigate(): void {
  if (props.link !== null) emit('navigate', props.link)
}
</script>

<template>
  <span class="ds-ref" :class="{ 'ds-ref--block': props.variant === 'block' }">
    <DsTooltip :label="props.value" class="ds-ref__tip">
      <component
        :is="props.link === null ? 'span' : 'button'"
        :id="`${rootId}-ref`"
        class="ds-ref__value"
        :class="{ 'ds-ref__value--link': props.link !== null }"
        :type="props.link === null ? undefined : 'button'"
        @click="navigate"
      >
        <span class="ds-ref__text">{{ props.value }}</span>
      </component>
      <button
        class="ds-ref__copy"
        type="button"
        :aria-label="copyAriaLabel"
        @click.stop="copy"
      >
        <span v-if="copied" class="ds-ref__copied">{{ translate('ds.common.copied') }}</span>
        <span v-else class="ds-ref__copy-glyph" aria-hidden="true">⧉</span>
      </button>
    </DsTooltip>
  </span>
</template>

<style scoped>
.ds-ref {
  display: inline-flex;
  max-width: 100%;
  min-width: 0;
}

.ds-ref--block {
  display: flex;
  width: 100%;
}

.ds-ref__tip {
  display: inline-flex;
  max-width: 100%;
  min-width: 0;
}

.ds-ref__value {
  display: inline-flex;
  overflow: hidden;
  min-width: 0;
  max-width: 100%;
  padding: 0 var(--orbit-space-half);
  font-family: var(--orbit-type-mono-family);
  font-size: var(--orbit-type-mono-md-size);
  line-height: var(--orbit-type-mono-md-line-height);
  color: var(--orbit-color-text-primary);
  background: var(--orbit-color-surface-secondary);
  border: none;
  border-radius: var(--orbit-radius-sm);
}

.ds-ref__value--link {
  color: var(--orbit-color-accent-primary);
  cursor: pointer;
}

.ds-ref__value--link:hover {
  text-decoration: underline;
}

/* TYPO-007: end truncation — the ellipsis keeps the END of the reference
   (name@major is the discriminating part). */
.ds-ref__text {
  overflow: hidden;
  direction: rtl;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ds-ref__text::before {
  content: '\200B';
}

.ds-ref__copy {
  display: inline-flex;
  flex: none;
  align-items: center;
  padding: 0 var(--orbit-space-half);
  color: var(--orbit-color-text-muted);
  background: transparent;
  border: none;
  cursor: pointer;
  opacity: 0;
}

.ds-ref:hover .ds-ref__copy,
.ds-ref__copy:focus-visible,
.ds-ref:focus-within .ds-ref__copy {
  opacity: 1;
}

.ds-ref__copy-glyph {
  font-size: var(--orbit-type-micro-size);
}

.ds-ref__copied {
  font-size: var(--orbit-type-micro-size);
  color: var(--orbit-color-text-primary);
  white-space: nowrap;
}
</style>
