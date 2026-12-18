/**
 * Prompt 04-06 — CUI-501 state mapping and action gating (§8).
 *
 * Covered scenarios: the exact 13+2 → 9 mapping (no tenth state), Degraded
 * rendered as running + warning (COLOR-STATE-003), transition flags, and
 * the CUI-503 action availability table (disabled + tooltip, never hidden).
 */

import { describe, expect, it } from 'vitest'

import {
  ACTION_LEGAL_STATES,
  PLUGIN_STATE_VIEWS,
  canUninstall,
  isActionAvailable,
  pluginStateView,
} from '@/services/plugin-states'
import { PLUGIN_STATES } from '@/types/core-api'
import { formatDataSize } from '@/services/plugins-data'

describe('CUI-501 — the mapping covers every architecture state exactly once', () => {
  it('has one entry per closed catalogue state, no more, no less', () => {
    expect(Object.keys(PLUGIN_STATE_VIEWS).sort()).toEqual([...PLUGIN_STATES].sort())
  })

  it('maps the persistent states onto the canonical table', () => {
    expect(pluginStateView('installed').uiState).toBe('idle')
    expect(pluginStateView('installed_invalid').uiState).toBe('failed')
    expect(pluginStateView('disabled').uiState).toBe('offline')
    expect(pluginStateView('active').uiState).toBe('running')
    expect(pluginStateView('paused').uiState).toBe('paused')
    expect(pluginStateView('uninstalled_data').uiState).toBe('offline')
  })

  it('maps the transient states onto pending/running/unknown with transitioning=true', () => {
    expect(pluginStateView('loading')).toMatchObject({ uiState: 'pending', transitioning: true })
    expect(pluginStateView('starting')).toMatchObject({ uiState: 'running', transitioning: true })
    expect(pluginStateView('pausing')).toMatchObject({ uiState: 'pending', transitioning: true })
    expect(pluginStateView('resuming')).toMatchObject({ uiState: 'pending', transitioning: true })
    expect(pluginStateView('stopping')).toMatchObject({ uiState: 'pending', transitioning: true })
    expect(pluginStateView('unloading')).toMatchObject({ uiState: 'unknown', transitioning: true })
  })

  it('maps the failure states — Degraded is running + warning, never a tenth state', () => {
    expect(pluginStateView('failed')).toMatchObject({ uiState: 'failed', warningLevel: null })
    expect(pluginStateView('degraded')).toMatchObject({
      uiState: 'running',
      warningLevel: 'warning',
      transitioning: false,
    })
    expect(pluginStateView('absent').uiState).toBe('unknown')
  })

  it('every entry carries an English i18n key (I18N-001)', () => {
    for (const view of Object.values(PLUGIN_STATE_VIEWS)) {
      expect(view.labelKey).toMatch(/^plugins\.state\./)
    }
  })
})

describe('CUI-503 — actions are gated by state, never hidden', () => {
  it('declares the legal source states of the arch. 06 §2 machine', () => {
    expect(ACTION_LEGAL_STATES.activate).toEqual(['installed', 'disabled'])
    expect(ACTION_LEGAL_STATES.resume).toEqual(['paused'])
    expect(ACTION_LEGAL_STATES.stop).toContain('active')
    expect(ACTION_LEGAL_STATES.deactivate).toContain('active')
  })

  it('refuses illegal transitions (activate on active, resume on running)', () => {
    expect(isActionAvailable('activate', 'active')).toBe(false)
    expect(isActionAvailable('resume', 'active')).toBe(false)
    expect(isActionAvailable('stop', 'disabled')).toBe(false)
    expect(isActionAvailable('deactivate', 'disabled')).toBe(false)
  })

  it('allows legal transitions (activate from installed, resume from paused)', () => {
    expect(isActionAvailable('activate', 'installed')).toBe(true)
    expect(isActionAvailable('resume', 'paused')).toBe(true)
    expect(isActionAvailable('deactivate', 'active')).toBe(true)
    expect(isActionAvailable('stop', 'degraded')).toBe(true)
  })

  it('uninstall is refused while a transition runs and for registry ghosts', () => {
    expect(canUninstall('active')).toBe(true)
    expect(canUninstall('failed')).toBe(true)
    expect(canUninstall('starting')).toBe(false)
    expect(canUninstall('unloading')).toBe(false)
    expect(canUninstall('absent')).toBe(false)
    expect(canUninstall('uninstalled_data')).toBe(false)
  })
})

describe('data-space formatting (CUI-509 — sizes only)', () => {
  it('formats bytes through GB without inventing precision', () => {
    expect(formatDataSize(0)).toBe('0 B')
    expect(formatDataSize(512)).toBe('512 B')
    expect(formatDataSize(2048)).toBe('2.0 KB')
    expect(formatDataSize(5 * 1024 * 1024)).toBe('5.2 MB')
  })
})
