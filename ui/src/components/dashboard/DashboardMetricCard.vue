<script setup lang="ts">
/**
 * One clickable metric card of the Dashboard (DASH-002/003, CUI-401).
 *
 * Pure display + navigation: the whole card is a single target (CARD-002,
 * no nested control), the value is `font.mono` `tabular-nums` (METRIC-001)
 * and missing data renders « — » with the unavailable glyph (METRIC-004).
 * A not-yet-delivered source stays `unknown`, never an error (AGENT-002).
 */
import { computed } from 'vue'

import { translate } from '@/i18n'
import { icon, ICON_SIZES } from '@/icons/registry'
import type { MetricCardModel } from '@/services/dashboard-data'

import DsStatusIndicator from '@/components/ds/data/DsStatusIndicator.vue'
import DsTooltip from '@/components/ds/data/DsTooltip.vue'

const props = defineProps<{ card: MetricCardModel; partial?: boolean }>()

const emit = defineEmits<{ navigate: [target: string] }>()

const missing = computed(() => props.card.value === null)
const failed = computed(() => props.card.subtextLevel === 'error' && props.card.subtext !== null)
const accessibleName = computed(() => {
  const value = missing.value ? translate('ds.metric.unavailable') : (props.card.value ?? '')
  return `${translate(props.card.labelKey)}: ${value}`
})
</script>

<template>
  <DsTooltip v-slot="{ tooltipId }" :label="accessibleName">
    <a
      class="dash-card"
      :href="props.card.target"
      :aria-label="accessibleName"
      :aria-describedby="tooltipId"
      :data-card="props.card.id"
      :data-missing="missing ? 'true' : 'false'"
      @click.prevent="emit('navigate', props.card.target)"
    >
      <span class="dash-card__header">
        <span class="dash-card__label">{{ translate(props.card.labelKey) }}</span>
        <!-- AGENT-002: the indicator is always present, `unknown` while loading. -->
        <DsStatusIndicator
          compact
          :state="props.card.status"
          :object="translate(props.card.labelKey)"
        />
      </span>
      <span class="dash-card__value-row">
        <span class="dash-card__value" :class="{ 'dash-card__value--missing': missing }">{{
          missing ? '—' : props.card.value
        }}</span>
        <span v-if="missing" class="dash-card__missing" aria-hidden="true">
          <component :is="icon('error')" :size="ICON_SIZES.sm" />
        </span>
      </span>
      <span
        v-if="failed"
        class="dash-card__subtext dash-card__subtext--error"
        :aria-label="translate('dashboard.card.inError', { count: props.card.subtext ?? '' })"
      >
        <component :is="icon('error')" :size="ICON_SIZES.sm" aria-hidden="true" />
        {{ translate('dashboard.card.inError', { count: props.card.subtext ?? '' }) }}
      </span>
      <!-- EMPTY-007: a partial source is announced, never hidden. -->
      <span
        v-if="props.partial"
        class="dash-card__partial"
        :title="translate('dashboard.partial.tooltip', { ok: 1, total: 2 })"
        :aria-label="translate('dashboard.partial.tooltip', { ok: 1, total: 2 })"
      >
        <component :is="icon('statusUnknown')" :size="ICON_SIZES.sm" aria-hidden="true" />
        {{ translate('dashboard.partial.badge') }}
      </span>
    </a>
  </DsTooltip>
</template>

<style scoped>
.dash-card {
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  min-width: 160px; /* DASH-002: shrink floor before wrapping. */
  padding: var(--orbit-layout-card-padding);
  background-color: var(--orbit-color-surface-primary);
  border: var(--orbit-border-width-hairline) solid var(--orbit-color-border-default);
  border-radius: var(--orbit-radius-lg);
  color: inherit;
  text-decoration: none;
  cursor: pointer;
  flex: 1;
}

.dash-card:hover {
  background-color: var(--orbit-color-surface-hover); /* SURF-004 / CARD-002. */
}

.dash-card:focus-visible {
  outline: var(--orbit-border-width-thick) solid var(--orbit-color-border-selected);
  outline-offset: 2px;
}

.dash-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--orbit-space-2);
}

.dash-card__label {
  font-size: var(--orbit-type-label-size);
  font-weight: var(--orbit-type-label-weight);
  color: var(--orbit-color-text-secondary);
}

.dash-card__value-row {
  display: flex;
  align-items: center;
  gap: var(--orbit-space-2);
}

.dash-card__value {
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-lg-size);
  line-height: var(--orbit-type-mono-lg-line-height);
  font-variant-numeric: tabular-nums; /* METRIC-001 / TYPO-008. */
  color: var(--orbit-color-text-primary);
}

.dash-card__value--missing {
  color: var(--orbit-color-text-muted);
}

.dash-card__subtext {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-1);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}

.dash-card__subtext--error {
  color: var(--orbit-color-feedback-error-fg);
}

.dash-card__partial {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-1);
  font-size: var(--orbit-type-caption-size);
  color: var(--orbit-color-text-muted);
}
</style>
