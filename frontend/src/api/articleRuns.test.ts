import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, createArticleRun } from './articleRuns'

describe('article run API client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('creates an article run through the backend initialization API', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          run_id: 'run_123',
          article_id: 'article_123',
          status: 'created',
          events_url: '/api/articles/runs/run_123/events',
        }),
        {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await createArticleRun({
      topic: 'AI 如何改变个人知识管理',
      audience: '中文自媒体读者',
      tone: '专业但易懂',
      article_style: 'practical_guide',
      target_platform: 'wechat_longform',
      expected_length: 3000,
      visual_preference: ['pexels', 'mermaid'],
      hitl_mode: 'required',
    })

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/articles/runs'),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          topic: 'AI 如何改变个人知识管理',
          audience: '中文自媒体读者',
          tone: '专业但易懂',
          article_style: 'practical_guide',
          target_platform: 'wechat_longform',
          expected_length: 3000,
          visual_preference: ['pexels', 'mermaid'],
          hitl_mode: 'required',
        }),
      }),
    )
    expect(result).toMatchObject({
      run_id: 'run_123',
      article_id: 'article_123',
      status: 'created',
    })
  })

  it('surfaces structured backend errors', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            code: 'invalid_run_state',
            detail: '当前任务状态不允许执行该操作。',
          }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      ),
    )

    await expect(
      createArticleRun({
        topic: 'AI',
      }),
    ).rejects.toMatchObject<ApiError>({
      code: 'invalid_run_state',
      detail: '当前任务状态不允许执行该操作。',
      status: 409,
    })
  })
})
