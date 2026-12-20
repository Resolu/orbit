<script setup lang="ts">
/**
 * DsChart (15-09 §5.2) — dependency-free, accessible SVG chart.
 *
 * The descriptor never declares a colour or an axis: the Host draws the
 * geometry from the resolved numbers and uses design-system tokens only.
 * A11Y-003 is structural: the chart is named (`role="img"` +
 * `aria-label`) and always paired with a textual table alternative, never
 * conveyed by colour alone. Invalid data is never drawn as a fake line:
 * a non-finite point makes the chart report invalid data instead.
 */
import { computed } from 'vue'

import { translate } from '@/i18n'

import type { ChartSeries } from '../types'

const props = withDefaults(
  defineProps<{
    series: ChartSeries[]
    /** Accessible name (required: an unnamed graphic is unusable). */
    name: string
    description?: string
    variant?: 'line' | 'bar' | 'area' | 'sparkline'
    xLabels?: string[]
    threshold?: number | null
    height?: number
    /** A11Y-003: the textual table alternative (default on). */
    tableFallback?: boolean
  }>(),
  {
    description: '',
    variant: 'line',
    xLabels: () => [],
    threshold: null,
    height: 160,
    tableFallback: true,
  },
)

/** Bounds mirrored from the descriptor schema (200 points per series). */
const MAX_POINTS_PER_SERIES = 200
const VIEW_WIDTH = 600

const hasInvalidPoint = computed(() =>
  props.series.some((entry) => entry.points.some((point) => !Number.isFinite(point))),
)

const cleanSeries = computed(() =>
  props.series.map((entry) => ({
    ...entry,
    points: entry.points.slice(0, MAX_POINTS_PER_SERIES),
  })),
)

const hasData = computed(() => cleanSeries.value.some((entry) => entry.points.length > 0))

const isSparkline = computed(() => props.variant === 'sparkline')

const padding = computed(() =>
  isSparkline.value
    ? { top: 2, right: 2, bottom: 2, left: 2 }
    : { top: 8, right: 8, bottom: 24, left: 40 },
)

const plot = computed(() => ({
  width: VIEW_WIDTH - padding.value.left - padding.value.right,
  height: Math.max(1, props.height - padding.value.top - padding.value.bottom),
}))

const categories = computed(() =>
  Math.max(
    1,
    ...cleanSeries.value.map((entry) => entry.points.length),
    props.xLabels.length,
  ),
)

const range = computed(() => {
  const values = cleanSeries.value.flatMap((entry) => entry.points)
  if (props.threshold !== null) values.push(props.threshold)
  if (values.length === 0) return { min: 0, max: 1 }
  const min = Math.min(...values)
  const max = Math.max(...values)
  if (props.variant === 'bar') return { min: Math.min(0, min), max: Math.max(0, max) }
  if (min === max) return { min: min - 1, max: max + 1 }
  return { min, max }
})

function x(index: number): number {
  const ratio = categories.value <= 1 ? 0.5 : index / (categories.value - 1)
  return padding.value.left + ratio * plot.value.width
}

function barX(category: number, seriesIndex: number, seriesCount: number): number {
  const categoryWidth = plot.value.width / categories.value
  const barWidth = categoryWidth / (seriesCount + 0.5)
  return (
    padding.value.left + category * categoryWidth + (seriesIndex + 0.25) * barWidth
  )
}

function barWidth(seriesCount: number): number {
  const categoryWidth = plot.value.width / categories.value
  return categoryWidth / (seriesCount + 0.5)
}

function y(value: number): number {
  const { min, max } = range.value
  const span = max - min || 1
  return padding.value.top + (1 - (value - min) / span) * plot.value.height
}

function baseline(): number {
  const { min, max } = range.value
  return y(Math.min(max, Math.max(min, 0)))
}

const thresholdY = computed(() => (props.threshold === null ? null : y(props.threshold)))

function linePoints(points: number[]): string {
  return points.map((value, index) => `${x(index)},${y(value)}`).join(' ')
}

function areaPath(points: number[]): string {
  if (points.length === 0) return ''
  const base = baseline()
  const top = points.map((value, index) => `${x(index)},${y(value)}`)
  return `M ${x(0)},${base} L ${top.join(' L ')} L ${x(points.length - 1)},${base} Z`
}

function seriesColor(index: number): string {
  return `var(--orbit-chart-series-${(index % 6) + 1})`
}

/** Label every nth category so at most eight x labels are drawn. */
const labelStep = computed(() => Math.max(1, Math.ceil(categories.value / 8)))

function xLabel(index: number): string {
  return props.xLabels[index] ?? String(index + 1)
}

function cellValue(seriesIndex: number, pointIndex: number): string {
  const entry = cleanSeries.value[seriesIndex]
  const value = entry?.points[pointIndex]
  return value === undefined ? '–' : String(value)
}
</script>

<template>
  <figure class="ds-chart" :class="`ds-chart--${props.variant}`">
    <p v-if="hasInvalidPoint" class="ds-chart__invalid" role="alert">
      {{ translate('ds.chart.invalid') }}
    </p>
    <p v-else-if="!hasData" class="ds-chart__empty">{{ translate('ds.chart.empty') }}</p>
    <template v-else>
      <svg
        class="ds-chart__svg"
        :viewBox="`0 0 ${VIEW_WIDTH} ${props.height}`"
        :height="props.height"
        :preserveAspectRatio="isSparkline ? 'none' : 'xMidYMid meet'"
        role="img"
        :aria-label="props.name"
      >
        <title>{{ props.name }}</title>
        <desc v-if="props.description">{{ props.description }}</desc>

        <template v-if="!isSparkline">
          <line
            class="ds-chart__axis"
            :x1="padding.left"
            :x2="VIEW_WIDTH - padding.right"
            :y1="padding.top + plot.height"
            :y2="padding.top + plot.height"
          />
          <line
            class="ds-chart__axis"
            :x1="padding.left"
            :x2="padding.left"
            :y1="padding.top"
            :y2="padding.top + plot.height"
          />
          <text class="ds-chart__tick" :x="padding.left - 4" :y="padding.top + 8" text-anchor="end">
            {{ range.max }}
          </text>
          <text
            class="ds-chart__tick"
            :x="padding.left - 4"
            :y="padding.top + plot.height"
            text-anchor="end"
          >
            {{ range.min }}
          </text>
        </template>

        <line
          v-if="thresholdY !== null && !isSparkline"
          class="ds-chart__threshold"
          :x1="padding.left"
          :x2="VIEW_WIDTH - padding.right"
          :y1="thresholdY"
          :y2="thresholdY"
        />

        <template v-for="(entry, seriesIndex) in cleanSeries" :key="seriesIndex">
          <template v-if="props.variant === 'bar'">
            <rect
              v-for="(value, pointIndex) in entry.points"
              :key="pointIndex"
              class="ds-chart__bar"
              :x="barX(pointIndex, seriesIndex, cleanSeries.length)"
              :width="Math.max(1, barWidth(cleanSeries.length) * 0.8)"
              :y="Math.min(y(value), baseline())"
              :height="Math.max(1, Math.abs(baseline() - y(value)))"
              :style="{ color: seriesColor(seriesIndex) }"
            />
          </template>
          <template v-else-if="props.variant === 'area'">
            <path
              class="ds-chart__area"
              :d="areaPath(entry.points)"
              :style="{ color: seriesColor(seriesIndex) }"
            />
            <polyline
              class="ds-chart__line"
              :points="linePoints(entry.points)"
              :style="{ color: seriesColor(seriesIndex) }"
            />
          </template>
          <polyline
            v-else
            class="ds-chart__line"
            :points="linePoints(entry.points)"
            :style="{ color: seriesColor(seriesIndex) }"
          />
        </template>

        <template v-if="!isSparkline">
          <text
            v-for="index in categories"
            v-show="(index - 1) % labelStep === 0"
            :key="index"
            class="ds-chart__tick"
            :x="x(index - 1)"
            :y="props.height - 6"
            text-anchor="middle"
          >
            {{ xLabel(index - 1) }}
          </text>
        </template>
      </svg>

      <figcaption v-if="cleanSeries.length > 1" class="ds-chart__legend">
        <span v-for="(entry, index) in cleanSeries" :key="index" class="ds-chart__legend-item">
          <span
            class="ds-chart__swatch"
            aria-hidden="true"
            :style="{ backgroundColor: seriesColor(index) }"
          ></span>
          {{ entry.label }}<template v-if="entry.unit"> ({{ entry.unit }})</template>
        </span>
      </figcaption>

      <!-- A11Y-003: the same data as text, never colour alone. -->
      <table v-if="props.tableFallback" class="ds-visually-hidden ds-chart__table">
        <caption>{{ props.name }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ translate('ds.chart.category') }}</th>
            <th v-for="(entry, index) in cleanSeries" :key="index" scope="col">
              {{ entry.label }}<template v-if="entry.unit"> ({{ entry.unit }})</template>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="index in categories" :key="index">
            <th scope="row">{{ xLabel(index - 1) }}</th>
            <td v-for="seriesIndex in cleanSeries.length" :key="seriesIndex">
              {{ cellValue(seriesIndex - 1, index - 1) }}
            </td>
          </tr>
        </tbody>
      </table>
    </template>
  </figure>
</template>

<style scoped>
.ds-chart {
  /* Data-series palette: semantic tokens only (no hard-coded colour). */
  --orbit-chart-series-1: var(--orbit-color-accent-500);
  --orbit-chart-series-2: var(--orbit-color-cyan-400);
  --orbit-chart-series-3: var(--orbit-color-violet-400);
  --orbit-chart-series-4: var(--orbit-color-green-400);
  --orbit-chart-series-5: var(--orbit-color-amber-500);
  --orbit-chart-series-6: var(--orbit-color-info-blue-400);
  display: flex;
  flex-direction: column;
  gap: var(--orbit-space-2);
  margin: 0;
  min-width: 0;
}

.ds-chart__svg {
  display: block;
  width: 100%;
  overflow: visible;
}

.ds-chart__axis {
  stroke: var(--orbit-color-border-default);
  stroke-width: 1;
}

.ds-chart__tick {
  fill: var(--orbit-color-text-muted);
  font-family: var(--orbit-font-mono);
  font-size: var(--orbit-type-mono-sm-size);
}

.ds-chart__threshold {
  stroke: var(--orbit-color-feedback-warning-fg);
  stroke-dasharray: 4 4;
  stroke-width: 1;
}

.ds-chart__line {
  fill: none;
  stroke: currentColor;
  stroke-linejoin: round;
  stroke-linecap: round;
  stroke-width: 2;
  vector-effect: non-scaling-stroke;
}

.ds-chart__area {
  fill: currentColor;
  fill-opacity: 0.16;
  stroke: none;
}

.ds-chart__bar {
  fill: currentColor;
}

.ds-chart--sparkline .ds-chart__line {
  stroke-width: 1.5;
}

.ds-chart__empty,
.ds-chart__invalid {
  margin: 0;
  color: var(--orbit-color-text-muted);
  font-size: var(--orbit-type-body-sm-size);
}

.ds-chart__invalid {
  color: var(--orbit-color-feedback-error-fg);
}

.ds-chart__legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--orbit-space-1) var(--orbit-space-3);
  color: var(--orbit-color-text-secondary);
  font-size: var(--orbit-type-caption-size);
}

.ds-chart__legend-item {
  display: inline-flex;
  align-items: center;
  gap: var(--orbit-space-1);
}

.ds-chart__swatch {
  width: var(--orbit-space-2);
  height: var(--orbit-space-2);
  border-radius: var(--orbit-radius-sm);
}
</style>
