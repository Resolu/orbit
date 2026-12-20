/**
 * Prompt 15-09 — UI Host rendering of `orbit.view/2`.
 *
 * Covered: Host revalidation of a v2 descriptor (invalid views never reach
 * the DOM), the five new nodes (Chart, Metric Card, Tabs, Columns,
 * Markdown), runtime refusal of invalid chart data, editable Form Layout
 * (bound values, every control, required, confirmation, named action args,
 * double submission, error_key) and the responsive Columns layout.
 */
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'

import PluginViewHost from '@/components/plugin-view/PluginViewHost.vue'
import { validateViewDescriptor } from '@/services/view-descriptor-validation'
import { useToastStore } from '@/stores/toasts'
import {
  CATALOG_V2_FIXTURE,
  descriptorV2Fixture,
  fakeApi,
  viewFixture,
} from './plugin-view-fixtures'

import type { FakeDescriptorApi } from './plugin-view-fixtures'

async function mountHost(api: FakeDescriptorApi) {
  const wrapper = mount(PluginViewHost, {
    props: { view: viewFixture(), api: api as unknown as never },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

function shadowOf(wrapper: ReturnType<typeof mount>): ShadowRoot {
  const host = wrapper.find('.plugin-view-host__shadow').element as HTMLElement | undefined
  if (host === undefined || host.shadowRoot === null) throw new Error('no shadow root')
  return host.shadowRoot
}

function buttonByText(
  root: HTMLElement | ShadowRoot,
  text: string,
): HTMLButtonElement | undefined {
  return Array.from(root.querySelectorAll('button')).find((button) =>
    button.textContent?.includes(text),
  ) as HTMLButtonElement | undefined
}

async function click(element: HTMLElement | undefined): Promise<void> {
  if (element === undefined) throw new Error('element not found')
  element.click()
  await flushPromises()
}

function v2Descriptor(): Record<string, unknown> {
  return descriptorV2Fixture()
}

function childById(descriptor: Record<string, unknown>, id: string): Record<string, unknown> {
  const root = descriptor['root'] as Record<string, unknown>
  const children = root['children'] as Array<Record<string, unknown>>
  const found = children.find((child) => child['id'] === id)
  if (found === undefined) throw new Error(`missing child ${id}`)
  return found
}

function tabItem(descriptor: Record<string, unknown>, id: string): Record<string, unknown> {
  const tabs = childById(descriptor, 'sections')
  const items = tabs['items'] as Array<Record<string, unknown>>
  const found = items.find((item) => item['id'] === id)
  if (found === undefined) throw new Error(`missing tab ${id}`)
  return found
}

function formOf(descriptor: Record<string, unknown>): Record<string, unknown> {
  const config = tabItem(descriptor, 'config')
  const children = config['children'] as Array<Record<string, unknown>>
  const form = children[0]
  if (form === undefined) throw new Error('missing form')
  return form
}

function fieldOf(descriptor: Record<string, unknown>, key: string): Record<string, unknown> {
  const fields = formOf(descriptor)['fields'] as Array<Record<string, unknown>>
  const found = fields.find((field) => field['key'] === key)
  if (found === undefined) throw new Error(`missing field ${key}`)
  return found
}

async function openConfigTab(wrapper: ReturnType<typeof mount>): Promise<void> {
  const shadow = shadowOf(wrapper)
  const tab = Array.from(shadow.querySelectorAll('[role="tab"]')).find((candidate) =>
    candidate.textContent?.includes('Configuration'),
  ) as HTMLButtonElement | undefined
  await click(tab)
}

beforeEach(() => {
  document.body.innerHTML = ''
})

describe('orbit.view/2 rendering (15-09 §5.3)', () => {
  it('renders Chart, Metric Card, Columns, Tabs and Markdown from a valid v2 descriptor', async () => {
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog: CATALOG_V2_FIXTURE }))
    const shadow = shadowOf(wrapper)
    // Columns: two declared columns.
    const columns = shadow.querySelector('.pv-columns') as HTMLElement
    expect(columns.style.getPropertyValue('--pv-columns')).toBe('2')
    // Chart: accessible named SVG + table fallback (A11Y-003).
    const svg = shadow.querySelector('svg[role="img"]')
    expect(svg?.getAttribute('aria-label')).toBe('Sleep duration')
    expect(shadow.querySelector('table')?.textContent).toContain('Sleep (h)')
    // Metric Card: value from a binding, unit, delta, partial status.
    expect(shadow.textContent).toContain('HRV')
    expect(shadow.textContent).toContain('ms')
    expect(shadow.querySelector('[data-state="partial"]')).not.toBeNull()
    // Tabs: only the active tab content is mounted (the inactive form is absent).
    expect(shadow.textContent).toContain('Advice')
    expect(shadow.querySelector('textarea')).toBeNull()
    // Markdown rendered as structured text, not HTML.
    expect(shadow.querySelector('.ds-markdown h2')?.textContent).toBe('Advice')
    wrapper.unmount()
  })

  it('rejects a v2-only node inside a v1 document (v1 stays closed)', async () => {
    const descriptor = v2Descriptor()
    descriptor['format'] = 'orbit.view/1'
    const wrapper = await mountHost(fakeApi({ descriptor }))
    expect(wrapper.find('.plugin-view-host__shadow').exists()).toBe(false)
    expect(wrapper.text()).toContain('is not responding')
    wrapper.unmount()
  })

  it('never mounts an invalid v2 descriptor: the Error Boundary replaces the view', async () => {
    const descriptor = v2Descriptor()
    const tabs = childById(descriptor, 'sections')
    tabs['active'] = 'missing-tab'
    const wrapper = await mountHost(fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE }))
    expect(wrapper.find('.plugin-view-host__shadow').exists()).toBe(false)
    expect(wrapper.text()).toContain('is not responding')
    wrapper.unmount()
  })
})

describe('orbit.view/2 Host revalidation (15-08 §4)', () => {
  it('accepts the reference v2 fixture', () => {
    const result = validateViewDescriptor(v2Descriptor())
    expect(result.issues).toEqual([])
    expect(result.valid).toBe(true)
  })

  it('rejects an unknown v2 node type', () => {
    const descriptor = v2Descriptor()
    const markdown = tabItem(descriptor, 'history')['children'] as Array<Record<string, unknown>>
    const node = markdown[0]
    if (node !== undefined) node['type'] = 'Raw Html'
    expect(validateViewDescriptor(descriptor).valid).toBe(false)
  })

  it('rejects a select without options and a duplicated field key', () => {
    const withoutOptions = v2Descriptor()
    delete fieldOf(withoutOptions, 'model')['options']
    expect(validateViewDescriptor(withoutOptions).valid).toBe(false)

    const duplicated = v2Descriptor()
    fieldOf(duplicated, 'enabled')['key'] = 'model'
    expect(validateViewDescriptor(duplicated).valid).toBe(false)
  })

  it('rejects an editable form without submit and an unknown submit action', () => {
    const noSubmit = v2Descriptor()
    delete formOf(noSubmit)['submit']
    expect(validateViewDescriptor(noSubmit).valid).toBe(false)

    const unknownAction = v2Descriptor()
    ;(formOf(unknownAction)['submit'] as Record<string, unknown>)['action'] = 'missing-action'
    expect(validateViewDescriptor(unknownAction).valid).toBe(false)
  })

  it('rejects a tree deeper than the 12-level bound', () => {
    const descriptor = v2Descriptor()
    let current = descriptor['root'] as Record<string, unknown>
    for (let index = 0; index < 12; index += 1) {
      const child: Record<string, unknown> = {
        id: `depth-${index}`,
        type: 'Panel',
        variant: 'standard',
        children: [],
      }
      current['children'] = [child]
      current = child
    }
    current['children'] = [
      { id: 'deep-text', type: 'Text', variant: 'body-md', text: { key: 'view.main.title' } },
    ]
    const result = validateViewDescriptor(descriptor)
    expect(result.valid).toBe(false)
    expect(result.issues.some((issue) => issue.message.includes('depth bound'))).toBe(true)
  })

  it('rejects a tree above the 500-node bound', () => {
    const descriptor = v2Descriptor()
    const root = descriptor['root'] as Record<string, unknown>
    root['children'] = Array.from({ length: 32 }, (_, group) => ({
      id: `group-${group}`,
      type: 'Panel',
      variant: 'standard',
      children: Array.from({ length: 32 }, (_, leaf) => ({
        id: `leaf-${group}-${leaf}`,
        type: 'Text',
        variant: 'body-md',
        text: { key: 'view.main.title' },
      })),
    }))
    const result = validateViewDescriptor(descriptor)
    expect(result.valid).toBe(false)
    expect(result.issues.some((issue) => issue.message.includes('500-node'))).toBe(true)
  })

  it('rejects Columns declaring more columns than children', () => {
    const descriptor = v2Descriptor()
    childById(descriptor, 'layout')['columns'] = 3
    expect(validateViewDescriptor(descriptor).valid).toBe(false)
  })

  it('rejects a Chart without table_fallback or with more than 6 series', () => {
    const noFallback = v2Descriptor()
    const chart = (childById(noFallback, 'layout')['children'] as Array<Record<string, unknown>>)[0]
    if (chart !== undefined) chart['a11y'] = { name_key: 'chart.sleep.name' }
    expect(validateViewDescriptor(noFallback).valid).toBe(false)

    const tooManySeries = v2Descriptor()
    const layout = childById(tooManySeries, 'layout')
    const chartNode = (layout['children'] as Array<Record<string, unknown>>)[0]
    const series = chartNode?.['series'] as Array<Record<string, unknown>>
    if (chartNode !== undefined && series[0] !== undefined) {
      chartNode['series'] = Array.from({ length: 7 }, () => series[0])
    }
    expect(validateViewDescriptor(tooManySeries).valid).toBe(false)
  })
})

describe('Chart runtime data (15-09 §5.3 task 10)', () => {
  it('confines a non-numeric bound point instead of drawing a fake line', async () => {
    const descriptor = v2Descriptor()
    descriptor['state'] = { ...(descriptor['state'] as Record<string, unknown>), trend: [1, 'x', 3] }
    const wrapper = await mountHost(fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE }))
    const shadow = shadowOf(wrapper)
    expect(shadow.querySelector('.ds-chart--line svg')).toBeNull()
    expect(shadow.textContent).toContain('This zone could not be rendered.')
    wrapper.unmount()
  })

  it('shows the empty chart state for an empty bound series', async () => {
    const descriptor = v2Descriptor()
    descriptor['state'] = { ...(descriptor['state'] as Record<string, unknown>), trend: [] }
    const chart = (childById(descriptor, 'layout')['children'] as Array<Record<string, unknown>>)[0]
    if (chart !== undefined) {
      const series = chart['series'] as unknown[]
      chart['series'] = [series[1]]
    }
    const wrapper = await mountHost(fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE }))
    const shadow = shadowOf(wrapper)
    expect(shadow.textContent).toContain('No data to display.')
    expect(shadow.querySelector('.ds-chart--line svg')).toBeNull()
    wrapper.unmount()
  })

  it('shows an em dash when the metric value is missing (METRIC-004)', async () => {
    const descriptor = v2Descriptor()
    const layout = childById(descriptor, 'layout')
    const metric = (layout['children'] as Array<Record<string, unknown>>)[1]
    if (metric !== undefined) {
      metric['value'] = { kind: 'binding', binding: { source: 'state', path: 'missing' } }
    }
    const wrapper = await mountHost(fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE }))
    const shadow = shadowOf(wrapper)
    const card = shadow.querySelector('.ds-metric')
    expect(card?.textContent).toContain('—')
    expect(card?.getAttribute('data-missing')).toBe('true')
    wrapper.unmount()
  })
})

describe('Tabs and Markdown (15-09 §5.3 tasks 9 and 12)', () => {
  it('mounts only the selected tab and switches to the form tab', async () => {
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog: CATALOG_V2_FIXTURE }))
    const shadow = shadowOf(wrapper)
    expect(shadow.querySelector('textarea')).toBeNull()
    await openConfigTab(wrapper)
    expect(shadow.querySelector('textarea')).not.toBeNull()
    expect(shadow.querySelector('.ds-markdown h2')).toBeNull()
    wrapper.unmount()
  })

  it('renders a hostile Markdown payload as inert text', async () => {
    const catalog = {
      ...CATALOG_V2_FIXTURE,
      'markdown.advice': '<script>alert(1)</script><img src=x onerror=alert(2)>',
    }
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog }))
    const shadow = shadowOf(wrapper)
    expect(shadow.querySelector('script')).toBeNull()
    expect(shadow.querySelector('img')).toBeNull()
    expect(shadow.textContent).toContain('<script>alert(1)</script>')
    wrapper.unmount()
  })
})

describe('editable Form Layout (15-08 §2.6, 15-09 §5.3 task 8)', () => {
  it('initialises the controls from the bindings and exposes options, rows and error_key', async () => {
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog: CATALOG_V2_FIXTURE }))
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    const textarea = shadow.querySelector('textarea') as HTMLTextAreaElement
    expect(textarea.value).toBe('1,2,3')
    expect(textarea.rows).toBe(4)
    expect(textarea.required).toBe(true)
    // Field-level error_key is displayed without being raw.
    expect(shadow.textContent).toContain('Effort is out of range')
    // Select options are resolved labels.
    const combobox = shadow.querySelector('[role="combobox"]') as HTMLButtonElement
    await click(combobox)
    expect(shadow.textContent).toContain('Model two')
    await click(buttonByText(shadow, 'Model two'))
    expect(combobox.textContent).toContain('Model two')
    wrapper.unmount()
  })

  it('submits the named values through the declared action, merged with its args', async () => {
    const descriptor = v2Descriptor()
    delete (formOf(descriptor)['submit'] as Record<string, unknown>)['confirm']
    const api = fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE })
    const wrapper = await mountHost(api)
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    await click(buttonByText(shadow, 'Submit'))
    expect(api.invoke).toHaveBeenCalledTimes(1)
    const request = api.invoke.mock.calls[0]?.[1] as { args: Record<string, unknown> }
    expect(request.args).toEqual({
      origin: 'view',
      prompt: '1,2,3',
      model: 'm1',
      enabled: true,
      checked: false,
      effort: 3,
    })
    wrapper.unmount()
  })

  it('edits every control type: toggle, checkbox and number', async () => {
    const descriptor = v2Descriptor()
    delete (formOf(descriptor)['submit'] as Record<string, unknown>)['confirm']
    const api = fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE })
    const wrapper = await mountHost(api)
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    const toggle = shadow.querySelector('[role="switch"]') as HTMLButtonElement
    await click(toggle)
    const checkbox = shadow.querySelector('input[type="checkbox"]') as HTMLInputElement
    checkbox.click()
    const number = shadow.querySelector('input[type="number"]') as HTMLInputElement
    number.value = '5'
    number.dispatchEvent(new Event('input'))
    await flushPromises()
    await click(buttonByText(shadow, 'Submit'))
    const request = api.invoke.mock.calls[0]?.[1] as { args: Record<string, unknown> }
    expect(request.args['enabled']).toBe(false)
    expect(request.args['checked']).toBe(true)
    expect(request.args['effort']).toBe(5)
    wrapper.unmount()
  })

  it('requires the confirmation before invoking when submit.confirm is present', async () => {
    const api = fakeApi({ descriptor: v2Descriptor(), catalog: CATALOG_V2_FIXTURE })
    const wrapper = await mountHost(api)
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    await click(buttonByText(shadow, 'Submit'))
    expect(api.invoke).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Save the configuration?')
    await click(buttonByText(wrapper.element.ownerDocument.body, 'Save'))
    expect(api.invoke).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('blocks a submission with a missing required field and focuses it', async () => {
    const descriptor = v2Descriptor()
    delete (formOf(descriptor)['submit'] as Record<string, unknown>)['confirm']
    const api = fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE })
    const wrapper = await mountHost(api)
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    const textarea = shadow.querySelector('textarea') as HTMLTextAreaElement
    textarea.value = ''
    textarea.dispatchEvent(new Event('input'))
    await flushPromises()
    await click(buttonByText(shadow, 'Submit'))
    expect(api.invoke).not.toHaveBeenCalled()
    expect(shadow.textContent).toContain('This field is required.')
    expect(shadow.activeElement ?? document.activeElement).toBe(textarea)
    wrapper.unmount()
  })

  it('prevents a double submission while the invocation is in flight', async () => {
    const descriptor = v2Descriptor()
    delete (formOf(descriptor)['submit'] as Record<string, unknown>)['confirm']
    const api = fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE })
    let release: (value: unknown) => void = () => {}
    api.invoke.mockImplementation(
      () =>
        new Promise((resolve) => {
          release = resolve
        }),
    )
    const wrapper = await mountHost(api)
    await openConfigTab(wrapper)
    const shadow = shadowOf(wrapper)
    const submit = buttonByText(shadow, 'Submit') as HTMLButtonElement
    submit.click()
    submit.click()
    await flushPromises()
    expect(api.invoke).toHaveBeenCalledTimes(1)
    // Every control is disabled while the submission is in flight.
    expect((shadow.querySelector('textarea') as HTMLTextAreaElement).disabled).toBe(true)
    release({ invocation_id: 'a3bb189e-8bf9-4888-9912-ace4e6543002', status: 'ok' })
    await flushPromises()
    wrapper.unmount()
  })
})

describe('Columns responsive layout (15-09 §5.3 task 11)', () => {
  it('collapses to one column under the compact breakpoint and restores the declared count', async () => {
    window.innerWidth = 1024
    window.dispatchEvent(new Event('resize'))
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog: CATALOG_V2_FIXTURE }))
    const columns = shadowOf(wrapper).querySelector('.pv-columns') as HTMLElement
    expect(columns.style.getPropertyValue('--pv-columns')).toBe('1')

    window.innerWidth = 1440
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    expect(columns.style.getPropertyValue('--pv-columns')).toBe('2')
    wrapper.unmount()
  })
})

describe('confined failures', () => {
  it('never shows a raw i18n key for a missing Tabs label', async () => {
    const catalog = { ...CATALOG_V2_FIXTURE }
    delete catalog['tabs.config']
    const wrapper = await mountHost(fakeApi({ descriptor: v2Descriptor(), catalog }))
    const shadow = shadowOf(wrapper)
    expect(shadow.textContent).not.toContain('tabs.config')
    expect(shadow.textContent).toContain('This zone could not be rendered.')
    wrapper.unmount()
  })

  it('keeps the toast store untouched by a confined chart error', async () => {
    const toasts = useToastStore()
    const descriptor = v2Descriptor()
    descriptor['state'] = { ...(descriptor['state'] as Record<string, unknown>), trend: [1, 'x'] }
    const wrapper = await mountHost(fakeApi({ descriptor, catalog: CATALOG_V2_FIXTURE }))
    expect(toasts.toasts).toHaveLength(0)
    wrapper.unmount()
  })
})
