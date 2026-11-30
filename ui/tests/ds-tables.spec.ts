import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DsDataList from '@/components/ds/tables/DsDataList.vue'
import DsKeyValueList from '@/components/ds/tables/DsKeyValueList.vue'
import DsTable from '@/components/ds/tables/DsTable.vue'
import type { TableColumn } from '@/components/ds/types'
import { useToastStore } from '@/stores/toasts'

const columns: TableColumn[] = [
  { key: 'name', label: 'Name', priority: 'primary', sortable: true },
  { key: 'duration', label: 'Duration', align: 'right', mono: true, sortable: true },
  { key: 'hash', label: 'Hash', priority: 'secondary', mono: true },
]

const rows = [
  { id: 'row-1', name: 'Charlie', duration: '3.0s', hash: 'ccc' },
  { id: 'row-2', name: 'Alpha', duration: '1.0s', hash: 'aaa' },
  { id: 'row-3', name: 'Bravo', duration: '2.0s', hash: 'bbb' },
]

function mountTable(overrides: Record<string, unknown> = {}) {
  return mount(DsTable, {
    attachTo: document.body,
    props: { label: 'Executions', columns, rows, ...overrides },
  })
}

afterEach(() => {
  vi.useRealTimers()
})

describe('table (TABLE-001..008)', () => {
  it('cycles sorting ascending → descending → unsorted', async () => {
    const wrapper = mountTable()
    const sort = wrapper.findAll('.ds-table__sort')[0]
    await sort?.trigger('click')
    expect(wrapper.emitted('sort')?.[0]).toEqual([{ key: 'name', direction: 'asc' }])
    expect(wrapper.findAll('.ds-table__row')[0]?.text()).toContain('Alpha')

    await sort?.trigger('click')
    expect(wrapper.emitted('sort')?.[1]).toEqual([{ key: 'name', direction: 'desc' }])
    expect(wrapper.findAll('.ds-table__row')[0]?.text()).toContain('Charlie')

    await sort?.trigger('click')
    expect(wrapper.emitted('sort')?.[2]).toEqual([{ key: null, direction: null }])
    expect(wrapper.findAll('.ds-table__row')[0]?.text()).toContain('Charlie')
    expect(wrapper.find('th[aria-sort="ascending"]').exists()).toBe(false)
  })

  it('selects a row, extends with Ctrl and keeps checkbox selection in sync', async () => {
    const wrapper = mountTable({ selectable: true })
    const tableRows = wrapper.findAll('.ds-table__row')
    await tableRows[0]?.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([['row-1']])

    await wrapper.setProps({ modelValue: ['row-1'] })
    await tableRows[1]?.trigger('click', { ctrlKey: true })
    expect(wrapper.emitted('update:modelValue')?.[1]).toEqual([['row-1', 'row-2']])
    await wrapper.setProps({ modelValue: ['row-1', 'row-2'] })
    expect(wrapper.findAll('.ds-table__row')[1]?.attributes('aria-selected')).toBe('true')
  })

  it('virtualises more than 200 rows and mounts only the visible window', () => {
    const many = Array.from({ length: 250 }, (_, index) => ({
      id: `bulk-${index}`,
      name: `Bulk row ${index}`,
      duration: `${index}.0s`,
      hash: `h${index}`,
    }))
    const wrapper = mountTable({ rows: many })
    expect(wrapper.find('table').attributes('data-virtualized')).toBe('true')
    expect(wrapper.find('table').attributes('aria-rowcount')).toBe('250')
    const mounted = wrapper.findAll('.ds-table__row').length
    expect(mounted).toBeGreaterThan(0)
    expect(mounted).toBeLessThan(250)
  })

  it('does not virtualise 200 rows or fewer', () => {
    const twoHundred = Array.from({ length: 200 }, (_, index) => ({
      id: `row-${index}`,
      name: `Row ${index}`,
      duration: '1.0s',
      hash: 'h',
    }))
    const wrapper = mountTable({ rows: twoHundred })
    expect(wrapper.find('table').attributes('data-virtualized')).toBe('false')
    expect(wrapper.findAll('.ds-table__row')).toHaveLength(200)
  })

  it('keeps rows visible when only part of the data loaded (EMPTY-007)', () => {
    const wrapper = mountTable({ partialError: 'Two shards did not respond.' })
    expect(wrapper.find('.ds-table-wrapper__banner').text()).toContain(
      'Some rows could not be loaded',
    )
    expect(wrapper.findAll('.ds-table__row')).toHaveLength(3)
  })

  it('shows dedicated empty and loading states', () => {
    const empty = mount(DsTable, { props: { label: 'Empty', columns, rows: [] } })
    expect(empty.text()).toContain('No rows')
    const loading = mount(DsTable, {
      props: { label: 'Loading', columns, rows: [], loading: true },
    })
    expect(loading.find('[role="status"]').exists()).toBe(true)
  })
})

describe('data list keyboard (DATA-008)', () => {
  it('moves focus with arrows and selects with Enter', async () => {
    const items = [
      { id: 'a', title: 'Alpha' },
      { id: 'b', title: 'Beta' },
      { id: 'c', title: 'Gamma' },
    ]
    const wrapper = mount(DsDataList, {
      attachTo: document.body,
      props: { label: 'Plugins', items, selectable: true },
    })
    const options = wrapper.findAll('[role="option"]')
    ;(options[0]?.element as HTMLElement).focus()
    await options[0]?.trigger('keydown', { key: 'ArrowDown' })
    await nextTick()
    expect(document.activeElement).toBe(options[1]?.element)

    await options[1]?.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('select')?.[0]?.[0]).toMatchObject({ id: 'b' })
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([['b']])
  })
})

describe('key/value list copy (KV-002)', () => {
  it('copies the exact value and confirms through a toast', async () => {
    vi.useFakeTimers()
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })
    const store = useToastStore()
    const wrapper = mount(DsKeyValueList, {
      props: {
        items: [
          { label: 'Identifier', value: 'abc-123', mono: true, copyable: true },
          { label: 'Version', value: '1.4.2' },
        ],
      },
    })
    const copy = wrapper.find('.ds-kv__copy')
    expect(copy.attributes('aria-label')).toBe('Copy')
    await copy.trigger('click')
    await flushPromises()

    expect(writeText).toHaveBeenCalledWith('abc-123')
    expect(store.toasts[0]?.title).toBe('Copied')
    expect(store.toasts[0]?.message).toBe('Identifier')
  })
})
