import { afterEach, describe, expect, it, vi } from 'vitest'

import { loadAdminAgentMetrics } from './admin'

describe('admin API client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loads agent metrics with time window query parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          window: {
            from: '2026-05-22T09:00:00Z',
            to: '2026-05-22T11:00:00Z',
            cache_hit: false,
            cache_ttl_seconds: 3600,
            cache_unavailable: false,
          },
          overall: {
            execution_count: 2,
            success_count: 1,
            failed_count: 1,
            success_rate: 0.5,
            failure_rate: 0.5,
            avg_duration_ms: 3500,
            max_duration_ms: 5000,
            total_duration_ms: 7000,
            prompt_tokens: 400,
            completion_tokens: 40,
            cost_usd: '0.003000',
          },
          by_agent: [],
          errors: [],
        }),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await loadAdminAgentMetrics({
      from: '2026-05-22T09:00:00Z',
      to: '2026-05-22T11:00:00Z',
      refresh: true,
    })

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining(
        '/api/admin/agent-metrics?from=2026-05-22T09%3A00%3A00Z&to=2026-05-22T11%3A00%3A00Z&refresh=true',
      ),
      expect.objectContaining({ method: 'GET' }),
    )
    expect(result.overall.avg_duration_ms).toBe(3500)
  })
})
