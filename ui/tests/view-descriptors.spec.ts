/**
 * Unit tests of the HTTP plugin-view client (03-06 §5.2, 04-08 slice).
 *
 * The Core serves the descriptor registry keyed by the fully qualified
 * `<plugin-id>.<view-id>`; the URL segment carries the **local** view id
 * (contract documented by `core/api/plugin_ui_routes.py`). These tests pin
 * that URL mapping — the E2E vertical slice exercises it end to end.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { HttpViewDescriptorApi } from '@/services/view-descriptors'

describe('HttpViewDescriptorApi', () => {
  const fetchMock = vi.fn<typeof fetch>()

  beforeEach(() => {
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }))
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('requests the descriptor with the local view id in the URL', async () => {
    const api = new HttpViewDescriptorApi({ fetchImpl: fetchMock })
    await api.getDescriptor('hello-world', 'hello-world.main')
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/plugins/hello-world/ui/views/main/descriptor',
      expect.anything(),
    )
  })

  it('leaves an already-local view id unchanged', async () => {
    const api = new HttpViewDescriptorApi({ fetchImpl: fetchMock })
    await api.getDescriptor('hello-world', 'main')
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/plugins/hello-world/ui/views/main/descriptor',
      expect.anything(),
    )
  })

  it('requests the i18n catalogue on the plugin namespace', async () => {
    const api = new HttpViewDescriptorApi({ fetchImpl: fetchMock })
    await api.getI18nCatalog('hello-world', 'en')
    expect(fetchMock).toHaveBeenCalledWith('/api/plugins/hello-world/ui/i18n/en', expect.anything())
  })
})
