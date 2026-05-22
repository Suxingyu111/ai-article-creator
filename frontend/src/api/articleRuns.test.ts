import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, createArticleRun, getArticleRunAgentLogs } from './articleRuns'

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

  it('loads agent execution logs for a run', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          run_id: 'run_123',
          summary: {
            total_agents: 1,
            running_count: 0,
            success_count: 1,
            failed_count: 0,
            total_duration_ms: 2500,
            slowest_agent: 'title_agent',
            first_started_at: '2026-05-22T10:00:00Z',
            last_finished_at: '2026-05-22T10:00:02.5Z',
          },
          items: [
            {
              id: 'aglog_123',
              run_id: 'run_123',
              agent_name: 'title_agent',
              node_name: 'title_agent',
              attempt: 1,
              status: 'SUCCESS',
              start_time: '2026-05-22T10:00:00Z',
              end_time: '2026-05-22T10:00:02.5Z',
              duration_ms: 2500,
              model: 'deepseek-chat',
              provider: 'deepseek',
              prompt_version: 'title_agent_v1',
              prompt_hash: 'sha256:test',
              input_summary: 'AI 如何改变个人知识管理',
              output_summary: '推荐标题',
              prompt_tokens: null,
              completion_tokens: null,
              cost_usd: null,
              error_code: null,
              error_message: null,
              created_at: '2026-05-22T10:00:00Z',
              updated_at: '2026-05-22T10:00:02.5Z',
            },
          ],
        }),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await getArticleRunAgentLogs('run_123')

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/articles/runs/run_123/agent-logs'),
      expect.objectContaining({ method: 'GET' }),
    )
    expect(result.summary.slowest_agent).toBe('title_agent')
    expect(result.items[0].duration_ms).toBe(2500)
  })
})
