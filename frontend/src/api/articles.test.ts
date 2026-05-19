import { afterEach, describe, expect, it, vi } from 'vitest'

import { listArticles } from './articles'

describe('articles API client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists articles for the current user', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [
            {
              id: 'article_123',
              title: 'AI 如何重塑个人知识管理',
              topic: 'AI 如何改变个人知识管理',
              status: 'completed',
              current_version_id: 'version_123',
              latest_run_id: 'run_123',
              updated_at: '2026-05-19T10:00:00Z',
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
        }),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await listArticles({ status: 'completed', keyword: '知识管理' })

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining(
        '/api/articles?status=completed&keyword=%E7%9F%A5%E8%AF%86%E7%AE%A1%E7%90%86',
      ),
      expect.objectContaining({ credentials: 'include' }),
    )
    expect(result.total).toBe(1)
    expect(result.items[0].latest_run_id).toBe('run_123')
  })
})
