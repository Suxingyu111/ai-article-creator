import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import EditorialQualityPanel from './EditorialQualityPanel.vue'
import type { ArticleRunEvent } from '../types/articleRuns'

describe('EditorialQualityPanel', () => {
  it('shows editorial gate scores, claim ledger and vision checks', () => {
    const wrapper = mount(EditorialQualityPanel, {
      props: {
        events: [
          createEvent('editorial.brief.created', {
            topic: 'AI 如何改变个人知识管理',
            reader_pain_points: ['收藏很多资料，但很少转成行动'],
          }),
          createEvent('editorial.title.checked', {
            passed: true,
            score: 86,
            issue_codes: [],
          }),
          createEvent('editorial.claims.checked', {
            high_risk_count: 2,
            unresolved_high_risk_count: 0,
          }),
          createEvent('asset.vision.checked', {
            passed: true,
            score: 82,
            slot_id: 'asset_slot_1',
            story_role: 'method',
          }),
          createEvent('editorial.final.checked', {
            passed: true,
            score: 88,
          }),
        ],
      },
    })

    expect(wrapper.text()).toContain('内容质量')
    expect(wrapper.text()).toContain('最终 88')
    expect(wrapper.text()).toContain('标题 86')
    expect(wrapper.text()).toContain('事实 2 项')
    expect(wrapper.text()).toContain('Vision 82')
    expect(wrapper.text()).toContain('收藏很多资料')
  })
})

function createEvent(event: string, data: Record<string, unknown>): ArticleRunEvent {
  return {
    id: `evt_${event}`,
    run_id: 'run_123',
    event,
    sequence: 1,
    created_at: '2026-05-22T00:00:00Z',
    data,
  }
}
