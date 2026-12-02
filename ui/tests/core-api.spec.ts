import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  CoreApiError,
  CoreAdminApiClient,
  parseApiError,
  type FetchInit,
} from '@/services/core-api'

function jsonResponse(status: number, body: unknown, requestId?: string): Response {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (requestId !== undefined) headers.set('X-Request-Id', requestId)
  return new Response(JSON.stringify(body), { status, headers })
}

function clientWith(
  responder: (url: string, init: FetchInit) => Response | Promise<Response>,
  token: string | null = 'loopback-token',
): { client: CoreAdminApiClient; calls: Array<{ url: string; init: FetchInit }> } {
  const calls: Array<{ url: string; init: FetchInit }> = []
  const client = new CoreAdminApiClient({
    tokenProvider: () => token,
    fetchImpl: async (input, init) => {
      const url = String(input)
      calls.push({ url, init })
      return await responder(url, init)
    },
  })
  return { client, calls }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('CoreAdminApiClient — requests (prompt 04-04 §5)', () => {
  it('sends the loopback token as a Bearer header on every request (OQ-05)', async () => {
    const { client, calls } = clientWith(() => jsonResponse(200, { items: [], total: 0 }))
    await client.listPlugins()
    expect(calls).toHaveLength(1)
    expect(calls[0]!.url).toBe('/api/core/plugins')
    expect((calls[0]!.init?.headers as Headers).get('Authorization')).toBe('Bearer loopback-token')
  })

  it('omits the Authorization header when no token is available', async () => {
    const { client, calls } = clientWith(() => jsonResponse(200, { items: [], total: 0 }), null)
    await client.getHealth()
    expect((calls[0]!.init?.headers as Headers).get('Authorization')).toBeNull()
  })

  it('forwards limit and cursor pagination parameters (arch. 10 §10)', async () => {
    const { client, calls } = clientWith(() => jsonResponse(200, { items: [], total: 0 }))
    await client.listPlugins({ limit: 25, cursor: 'off_25' })
    expect(calls[0]!.url).toBe('/api/core/plugins?limit=25&cursor=off_25')
  })

  it('encodes the plugin id in detail and health paths', async () => {
    const { client, calls } = clientWith(() => jsonResponse(200, {}))
    await client.getPlugin('hello world')
    await client.getPluginHealth('hello world')
    expect(calls[0]!.url).toBe('/api/core/plugins/hello%20world')
    expect(calls[1]!.url).toBe('/api/core/plugins/hello%20world/health')
  })

  it('POSTs lifecycle actions and carries the uninstall body (LC-008)', async () => {
    const accepted = {
      operation_id: 'op_1',
      plugin_id: 'p',
      operation: 'uninstall',
      status: 'accepted',
      detail: null,
    }
    const { client, calls } = clientWith(() => jsonResponse(202, accepted))
    await client.uninstall('p', { purge_data: true, confirmed: true })
    expect(calls[0]!.init?.method).toBe('POST')
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({
      purge_data: true,
      confirmed: true,
    })
  })
})

describe('CoreAdminApiClient — 04-06 additions (resume, purge-data, install)', () => {
  it('POSTs resume and purge-data to their dedicated operations', async () => {
    const accepted = {
      operation_id: 'op_1',
      plugin_id: 'p',
      operation: 'resume',
      status: 'accepted',
      detail: null,
    }
    const { client, calls } = clientWith(() => jsonResponse(202, accepted))
    await client.resume('p')
    expect(calls[0]!.url).toBe('/api/core/plugins/p/resume')
    expect(calls[0]!.init?.method).toBe('POST')
    await client.purgeData('p')
    expect(calls[1]!.url).toBe('/api/core/plugins/p/purge-data')
    expect(JSON.parse(String(calls[1]!.init?.body))).toEqual({ confirmed: true })
  })

  it('sendArchive posts the raw zip body to the preflight endpoint (SEC-005)', async () => {
    const report = {
      plugin_id: 'hello-world',
      name: 'Hello World',
      version: '1.0.0',
      description: '',
      author: null,
      license: null,
      execution_mode: 'inprocess',
      sha256: 'abc',
      packages: [],
      recommended_permissions: [],
      recommended_tools: [],
      tools: [],
      capabilities: [],
      manifest_valid: true,
      manifest_issues: [],
      dependencies_ok: true,
      dependency_conflicts: [],
      packages_checked: [],
      dependency_warning: '',
      blocking: false,
      blocked_reason: '',
    }
    const { client, calls } = clientWith(() => jsonResponse(200, report))
    const archive = new Blob(['zip-bytes'], { type: 'application/zip' })
    const result = await client.installPreflight(archive)
    expect(result.plugin_id).toBe('hello-world')
    expect(calls[0]!.url).toBe('/api/core/plugins/install/preflight')
    expect(calls[0]!.init?.method).toBe('POST')
    expect((calls[0]!.init?.headers as Headers).get('Content-Type')).toBe('application/zip')
  })

  it('refuses an archive above the 64 MiB cap before any request (SEC-005)', async () => {
    const { client, calls } = clientWith(() => jsonResponse(200, {}))
    const huge = { size: 65 * 1024 * 1024 } as Blob
    await expect(client.installPreflight(huge)).rejects.toMatchObject({
      code: 'VALIDATION_FAILED',
    })
    expect(calls).toHaveLength(0)
  })

  it('surfaces a blocked installation (RT-005) as a typed error carrying the report', async () => {
    const { client } = clientWith(() =>
      jsonResponse(409, {
        error: {
          code: 'VALIDATION_FAILED',
          message: 'Dependency conflict',
          request_id: 'req-1',
          details: { conflicts: ['orbit-sdk>=2,<3'] },
        },
      }),
    )
    const archive = new Blob(['zip-bytes'], { type: 'application/zip' })
    await expect(client.installArchive(archive)).rejects.toMatchObject({
      code: 'VALIDATION_FAILED',
      status: 409,
      requestId: 'req-1',
    })
  })
})

describe('CoreAdminApiClient — normalised errors (API-ERR-001/002)', () => {
  it('throws a typed 404 NOT_FOUND error with the request_id correlation', async () => {
    const { client } = clientWith(() =>
      jsonResponse(
        404,
        {
          error: {
            code: 'NOT_FOUND',
            message: "Unknown plugin 'ghost'.",
            plugin_id: 'ghost',
            request_id: 'req_abc',
          },
        },
        'req_abc',
      ),
    )
    const error = await client.getPlugin('ghost').catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(CoreApiError)
    const typed = error as CoreApiError
    expect(typed.code).toBe('NOT_FOUND')
    expect(typed.status).toBe(404)
    expect(typed.requestId).toBe('req_abc')
    expect(typed.pluginId).toBe('ghost')
  })

  it('normalises a 401 UNAUTHENTICATED refusal', async () => {
    const { client } = clientWith(() =>
      jsonResponse(401, {
        error: {
          code: 'UNAUTHENTICATED',
          message: 'Missing or invalid token.',
          request_id: 'req_x',
        },
      }),
    )
    await expect(client.listPlugins()).rejects.toMatchObject({ code: 'UNAUTHENTICATED' })
  })

  it('falls back to INTERNAL for a non-JSON error body — no raw exception', async () => {
    const { client } = clientWith(
      () =>
        new Response('<html>gateway exploded</html>', {
          status: 502,
          headers: { 'X-Request-Id': 'req_bad' },
        }),
    )
    const error = await client.getHealth().catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(CoreApiError)
    expect((error as CoreApiError).code).toBe('INTERNAL')
    expect((error as CoreApiError).requestId).toBe('req_bad')
  })

  it('maps a network failure to the NETWORK code', async () => {
    const client = new CoreAdminApiClient({
      tokenProvider: () => 't',
      fetchImpl: async () => {
        throw new TypeError('fetch failed')
      },
    })
    await expect(client.getHealth()).rejects.toMatchObject({ code: 'NETWORK' })
  })

  it('maps a malformed success payload to INVALID_RESPONSE', async () => {
    const { client } = clientWith(() => new Response('not json', { status: 200 }))
    await expect(client.getHealth()).rejects.toMatchObject({ code: 'INVALID_RESPONSE' })
  })
})

describe('parseApiError — strict body validation (CUI-202)', () => {
  it('accepts a well-formed common error body', () => {
    const error = parseApiError(
      { error: { code: 'VALIDATION_FAILED', message: 'bad', request_id: 'req_1' } },
      422,
    )
    expect(error.code).toBe('VALIDATION_FAILED')
    expect(error.requestId).toBe('req_1')
  })

  it('downgrades unknown codes to INTERNAL (closed catalogue)', () => {
    const error = parseApiError({ error: { code: 'NOT_A_CANONICAL_CODE', message: 'x' } }, 400)
    expect(error.code).toBe('INTERNAL')
  })

  it('never crashes on a non-object body and falls back to INTERNAL', () => {
    expect(parseApiError(null, 500).code).toBe('INTERNAL')
    expect(parseApiError('boom', 500).code).toBe('INTERNAL')
    expect(parseApiError({ error: 'not-a-map' }, 500).code).toBe('INTERNAL')
  })
})
