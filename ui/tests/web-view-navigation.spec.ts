/**
 * 15-02: the navigation payload carries the rendering mode additively.
 * A payload without `renderer` (older Core) stays declarative; a web view
 * always carries its entry page; a malformed web declaration is dropped.
 */
import { describe, expect, it } from 'vitest'

import { parseNavigationEvent } from '@/services/navigation-events'

const base = {
  operation: 'added',
  plugin_id: 'demo',
  view_id: 'demo.main',
  label: 'Main',
  icon: 'bot',
  route: '/plugins/demo/main',
  section: 'default',
  permission: null,
  title: null,
  description: null,
  shortcuts: [],
  ui_version: '1.1.0',
}

describe('web view navigation payload (15-02)', () => {
  it('defaults a payload without renderer to declarative', () => {
    const parsed = parseNavigationEvent(base)
    expect(parsed?.renderer).toBe('declarative')
    expect(parsed?.web_entry).toBeNull()
  })

  it('keeps the web renderer and its entry page', () => {
    const parsed = parseNavigationEvent({
      ...base,
      renderer: 'web',
      web_entry: 'index.html',
    })
    expect(parsed?.renderer).toBe('web')
    expect(parsed?.web_entry).toBe('index.html')
  })

  it('rejects an unknown renderer', () => {
    expect(parseNavigationEvent({ ...base, renderer: 'canvas' })).toBeNull()
  })

  it('rejects a web view without an entry page', () => {
    expect(parseNavigationEvent({ ...base, renderer: 'web' })).toBeNull()
  })
})
