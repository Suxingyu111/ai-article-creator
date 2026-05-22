import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AgentTimeline from './AgentTimeline.vue'
import type { ArticleRunEvent } from '../types/articleRuns'

describe('AgentTimeline', () => {
  it('shows agent duration and failed status from execution events', () => {
    const wrapper = mount(AgentTimeline, {
      props: {
        events: [
          createEvent('agent.started', { agent_name: 'title_agent' }, 1),
          createEvent('agent.completed', { agent_name: 'title_agent', duration_ms: 2500 }, 2),
          createEvent('agent.started', { agent_name: 'body_agent' }, 3),
          createEvent(
            'agent.failed',
            {
              agent_name: 'body_agent',
              duration_ms: 5100,
              error_message: '模型超时',
            },
            4,
          ),
        ],
      },
    })

    expect(wrapper.text()).toContain('标题生成 Agent')
    expect(wrapper.text()).toContain('2.5s')
    expect(wrapper.text()).toContain('正文创作 Agent')
    expect(wrapper.text()).toContain('失败')
    expect(wrapper.text()).toContain('模型超时')
  })
})

function createEvent(
  event: string,
  data: Record<string, unknown>,
  sequence: number,
): ArticleRunEvent {
  return {
    id: `evt_${sequence}`,
    run_id: 'run_123',
    event,
    sequence,
    created_at: '2026-05-22T00:00:00Z',
    data,
  }
}
