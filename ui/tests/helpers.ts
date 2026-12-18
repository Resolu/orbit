/** Shared test doubles for the Core health endpoint. */

export function jsonFetch(body: unknown, ok = true): typeof fetch {
  return (async () => ({
    ok,
    status: ok ? 200 : 503,
    json: async () => body,
  })) as unknown as typeof fetch
}

export function failingFetch(): typeof fetch {
  return (async () => {
    throw new Error('Network unreachable')
  }) as unknown as typeof fetch
}

export const healthyReport = {
  status: 'running',
  components: [
    { name: 'http', state: 'running' },
    { name: 'plugins', state: 'running' },
  ],
}
