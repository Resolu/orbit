/**
 * DsMarkdown (15-09 §5.2, SEC-006): a bounded Markdown subset rendered
 * without `v-html`. Hostile plugin content stays inert text, and only
 * validated internal links become anchors.
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DsMarkdown from '@/components/ds/data/DsMarkdown.vue'
import { MAX_MARKDOWN_LENGTH } from '@/components/ds/data/markdown'

function render(text: string) {
  return mount(DsMarkdown, { props: { text } })
}

describe('DsMarkdown', () => {
  it('renders the supported subset as structured text', () => {
    const wrapper = render(
      ['## Title', '', 'A **strong** and _soft_ word with `code`.', '', '- one', '- two'].join(
        '\n',
      ),
    )
    expect(wrapper.find('h2').text()).toBe('Title')
    expect(wrapper.find('strong').text()).toBe('strong')
    expect(wrapper.find('em').text()).toBe('soft')
    expect(wrapper.find('code').text()).toBe('code')
    expect(wrapper.findAll('li')).toHaveLength(2)
  })

  it('renders a validated internal link as an anchor', () => {
    const wrapper = render('Open the [dashboard](/dashboard) page.')
    const anchor = wrapper.find('a')
    expect(anchor.exists()).toBe(true)
    expect(anchor.attributes('href')).toBe('/dashboard')
    expect(anchor.text()).toBe('dashboard')
  })

  it('refuses external and scheme links: the label stays text, no href', () => {
    const external = render('[site](https://example.com)')
    expect(external.find('a').exists()).toBe(false)
    expect(external.text()).toContain('site')

    const scheme = render('[click](javascript:alert(1))')
    expect(scheme.find('a').exists()).toBe(false)
    expect(scheme.html()).not.toContain('javascript:')
    expect(scheme.text()).toContain('click')
  })

  it('keeps a <script> payload inert text, never an element', () => {
    const wrapper = render('<script>alert("pwned")</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.text()).toContain('<script>alert("pwned")</script>')
  })

  it('keeps an <img onerror> payload inert, never an element', () => {
    const wrapper = render('<img src=x onerror="alert(1)">')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.html()).toContain('&lt;img')
  })

  it('never interprets raw HTML as markup', () => {
    const wrapper = render('<b>not bold</b> <a href="/x">no link</a>')
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.text()).toContain('<b>not bold</b>')
  })

  it('bounds the resolved text to 8 KiB', () => {
    const wrapper = render('a'.repeat(MAX_MARKDOWN_LENGTH + 500))
    expect(wrapper.attributes('data-truncated')).toBe('true')
    expect((wrapper.text().match(/a/g) ?? []).length).toBe(MAX_MARKDOWN_LENGTH)
  })
})
