/**
 * DsChart (15-09 §5.2, A11Y-003): accessible SVG, multi-series, variants,
 * table fallback, empty and invalid data. The chart never draws a value it
 * could not read as a finite number.
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DsChart from '@/components/ds/data/DsChart.vue'

const series = [
  { label: 'Latency', unit: 'ms', points: [10, 20, 15] },
  { label: 'Errors', points: [1, 0, 2] },
]

describe('DsChart', () => {
  it('renders an accessible named SVG with one polyline per series', () => {
    const wrapper = mount(DsChart, {
      props: { series, name: 'Latency and errors', xLabels: ['Mon', 'Tue', 'Wed'] },
    })
    const svg = wrapper.find('svg')
    expect(svg.exists()).toBe(true)
    expect(svg.attributes('role')).toBe('img')
    expect(svg.attributes('aria-label')).toBe('Latency and errors')
    expect(wrapper.findAll('polyline.ds-chart__line')).toHaveLength(2)
    // Colour comes from a token-backed custom property, never a hex literal.
    expect(wrapper.find('polyline').attributes('style')).toContain('var(--orbit-chart-series-1)')
    expect(wrapper.find('polyline').attributes('style')).not.toMatch(/#[0-9a-f]{3,6}/i)
  })

  it('exposes the same data as a textual table fallback', () => {
    const wrapper = mount(DsChart, {
      props: { series, name: 'Latency and errors', xLabels: ['Mon', 'Tue', 'Wed'] },
    })
    const table = wrapper.find('table')
    expect(table.exists()).toBe(true)
    expect(table.text()).toContain('Latency (ms)')
    expect(table.text()).toContain('Mon')
    expect(table.text()).toContain('20')
    expect(table.text()).toContain('2')
    // Missing points are explicit, never silently zero.
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
  })

  it('can omit the table fallback for a decorative embedding', () => {
    const wrapper = mount(DsChart, {
      props: { series, name: 'Spark', tableFallback: false },
    })
    expect(wrapper.find('table').exists()).toBe(false)
  })

  it('renders the bar, area and sparkline variants', () => {
    const bar = mount(DsChart, { props: { series, name: 'Bars', variant: 'bar' } })
    expect(bar.findAll('rect.ds-chart__bar').length).toBeGreaterThan(0)
    const area = mount(DsChart, { props: { series, name: 'Area', variant: 'area' } })
    expect(area.findAll('path.ds-chart__area')).toHaveLength(2)
    const spark = mount(DsChart, {
      props: { series, name: 'Spark', variant: 'sparkline', height: 24 },
    })
    expect(spark.classes()).toContain('ds-chart--sparkline')
    expect(spark.find('svg').exists()).toBe(true)
  })

  it('draws the threshold when provided', () => {
    const wrapper = mount(DsChart, { props: { series, name: 'Threshold', threshold: 12 } })
    expect(wrapper.find('line.ds-chart__threshold').exists()).toBe(true)
  })

  it('shows an empty state instead of an empty SVG', () => {
    const wrapper = mount(DsChart, { props: { series: [], name: 'Nothing' } })
    expect(wrapper.find('svg').exists()).toBe(false)
    expect(wrapper.find('.ds-chart__empty').text()).toBe('No data to display.')
  })

  it('refuses a non-finite point instead of drawing a fake line', () => {
    const wrapper = mount(DsChart, {
      props: { series: [{ label: 'Broken', points: [1, Number.NaN, 3] }], name: 'Broken' },
    })
    expect(wrapper.find('svg').exists()).toBe(false)
    expect(wrapper.find('[role="alert"]').text()).toContain('invalid')
  })

  it('labels multiple series with a text legend (never colour alone)', () => {
    const wrapper = mount(DsChart, { props: { series, name: 'Legend' } })
    const legend = wrapper.find('.ds-chart__legend')
    expect(legend.text()).toContain('Latency')
    expect(legend.text()).toContain('Errors')
  })
})
