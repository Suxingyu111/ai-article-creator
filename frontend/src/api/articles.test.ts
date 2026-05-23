import { afterEach, describe, expect, it, vi } from 'vitest'

import { archiveArticle, createArticleVersion, listArticleAssets, listArticles } from './articles'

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
            asset_count: 2,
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
    expect(result.items[0].asset_count).toBe(2)
  })

  it('lists article assets for the editor asset panel', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify([
          {
            id: 'asset_123',
            article_id: 'article_123',
            run_id: 'run_123',
            provider: 'svg',
            asset_type: 'svg',
            title: '知识管理行动闭环',
            prompt: 'knowledge management loop',
            source_url: null,
            storage_url: '/generated-assets/run_123/asset_slot_1.svg',
            section_id: 'section_1',
            target_block_id: 'section_1_p1',
            paragraph_index: 1,
            placement_kind: 'inline',
            match_score: 86,
            selected_reason: '候选素材与段落意图匹配。',
            metadata: { slot_id: 'asset_slot_1', match_score: 86 },
            created_at: '2026-05-19T10:00:00Z',
          },
        ]),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await listArticleAssets('article_123')

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/articles/article_123/assets'),
      expect.objectContaining({ credentials: 'include' }),
    )
    expect(result[0].provider).toBe('svg')
    expect(result[0].metadata.slot_id).toBe('asset_slot_1')
    expect(result[0].target_block_id).toBe('section_1_p1')
    expect(result[0].match_score).toBe(86)
  })

  it('archives an article as the delete action', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 'article_123', status: 'archived' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await archiveArticle('article_123')

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/articles/article_123/archive'),
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
      }),
    )
    expect(result.status).toBe('archived')
  })

  it('creates a new article version for manual workspace saves', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          article_id: 'article_123',
          version_id: 'version_2',
          version_no: 2,
          status: 'completed',
        }),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await createArticleVersion('article_123', {
      base_version_id: 'version_1',
      title: '新标题',
      content_markdown: '# 新标题\n\n新正文',
      content_json: { type: 'document' },
      save_reason: 'manual_edit',
    })

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/articles/article_123/versions'),
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({
          base_version_id: 'version_1',
          title: '新标题',
          content_markdown: '# 新标题\n\n新正文',
          content_json: { type: 'document' },
          save_reason: 'manual_edit',
        }),
      }),
    )
    expect(result.version_id).toBe('version_2')
  })
})
