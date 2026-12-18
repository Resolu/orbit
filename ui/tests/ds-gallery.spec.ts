import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { FUNCTIONAL_STATES } from '@/components/ds/types'
import { stateLabel } from '@/components/ds/status'
import ComponentGallery from '@/dev/ComponentGallery.vue'

function walk(root: string): string[] {
  return readdirSync(root).flatMap((entry) => {
    const full = join(root, entry)
    return statSync(full).isDirectory() ? walk(full) : [full]
  })
}

function accessibleName(element: Element): string {
  const labelledBy = element.getAttribute('aria-labelledby')
  if (labelledBy) {
    const text = labelledBy
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent ?? '')
      .join(' ')
      .trim()
    if (text) return text
  }
  const label = element.getAttribute('aria-label')?.trim()
  if (label) return label
  const id = element.getAttribute('id')
  const associated = id ? document.querySelector(`label[for="${id}"]`) : null
  if (associated?.textContent?.trim()) return associated.textContent.trim()
  const content = element.textContent?.trim()
  if (content) return content
  return element.getAttribute('title')?.trim() ?? ''
}

describe('component gallery (CUI-1701, COMP-USE-004)', () => {
  it('showcases every component exported by the library', () => {
    const barrel = readFileSync('src/components/ds/index.ts', 'utf8')
    const gallery = readFileSync('src/dev/ComponentGallery.vue', 'utf8')
    // DsField and DsActionMenu are internal primitives, not standalone catalogue entries.
    const internal = new Set(['DsField', 'DsActionMenu'])
    const exported = [...barrel.matchAll(/export \{ default as (Ds\w+) \}/g)]
      .map((match) => match[1]!)
      .filter((name) => !internal.has(name))
    expect(exported.length).toBeGreaterThanOrEqual(38)
    for (const name of exported) {
      expect(gallery, `${name} is missing from the gallery`).toContain(`<${name}`)
    }
  })

  it('renders the nine canonical states with glyph and label', () => {
    const wrapper = mount(ComponentGallery, { attachTo: document.body })
    for (const state of FUNCTIONAL_STATES) {
      const indicator = wrapper.find(`.ds-status[data-state="${state}"]`)
      expect(indicator.exists(), `missing gallery state ${state}`).toBe(true)
      expect(indicator.text()).toContain(stateLabel(state))
      expect(indicator.attributes('aria-label')).toContain(stateLabel(state))
    }
  })

  it('gives every interactive control an accessible name', () => {
    const wrapper = mount(ComponentGallery, { attachTo: document.body })
    const root = wrapper.element as HTMLElement
    const buttons = [...root.querySelectorAll('button')]
    expect(buttons.length).toBeGreaterThan(40)
    for (const button of buttons) {
      expect(accessibleName(button), `unnamed button: ${button.outerHTML.slice(0, 120)}`).not.toBe(
        '',
      )
    }

    for (const input of [...root.querySelectorAll('input')]) {
      const id = input.getAttribute('id')
      const labels = id ? [...root.querySelectorAll(`label[for="${id}"]`)] : []
      const labelText = labels
        .filter((label) => label.getAttribute('aria-hidden') !== 'true')
        .map((label) => label.textContent?.trim() ?? '')
        .join(' ')
        .trim()
      const named =
        input.getAttribute('aria-label') || input.getAttribute('aria-labelledby') || labelText
      expect(named, `unnamed input: ${input.outerHTML.slice(0, 120)}`).toBeTruthy()
    }
  })

  it('wires every icon button to both an aria-label and its tooltip', () => {
    const wrapper = mount(ComponentGallery, { attachTo: document.body })
    const iconButtons = wrapper.findAll('.ds-icon-button')
    expect(iconButtons.length).toBeGreaterThan(0)
    for (const button of iconButtons) {
      expect(button.attributes('aria-label')).toBeTruthy()
      expect(button.element.closest('.ds-tooltip-trigger')).not.toBeNull()
    }
  })
})

describe('no raw values in the design-system library (V-01..V-04)', () => {
  const css = readFileSync('src/styles/ds.css', 'utf8')
  const sources = walk('src/components/ds').filter((file) => file.endsWith('.vue'))
  const rawColour = /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(/i
  const rawTime = /\b\d+(?:\.\d+)?m?s\b/

  it('uses semantic tokens for every colour and duration', () => {
    expect(css).not.toMatch(rawColour)
    expect(css).not.toMatch(rawTime)
    for (const file of sources) {
      const source = readFileSync(file, 'utf8')
      expect(source, `${file} contains a raw colour`).not.toMatch(rawColour)
      expect(source, `${file} contains a raw duration`).not.toMatch(rawTime)
    }
  })

  it('drives every animation from animation tokens', () => {
    const animations = [...css.matchAll(/animation:\s*([^;]+);/g)].map((match) => match[1]!)
    expect(animations.length).toBeGreaterThan(0)
    for (const animation of animations) {
      if (animation.trim() === 'none') continue
      expect(animation).toMatch(/var\(--orbit-animation-duration-/)
    }
  })
})
