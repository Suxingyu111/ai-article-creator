import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AssetStrategyPanel from './AssetStrategyPanel.vue'

describe('AssetStrategyPanel', () => {
  it('shows asset placement and match evidence', () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_123',
            provider: 'pexels',
            asset_type: 'image',
            title: '深圳现代科技建筑外观',
            storage_url: '/generated-assets/run_123/asset_slot_1.jpg',
            metadata: {
              section_id: 'section_1',
              target_block_id: 'section_1_p1',
              paragraph_index: 1,
              match_score: 88,
              selected_reason: '候选素材与段落意图匹配。',
              paragraph_excerpt: '腾讯滨海大厦展现深圳科技产业的创新氛围。',
            },
          },
        ],
      },
    })

    expect(wrapper.text()).toContain('section_1 · 第 1 段')
    expect(wrapper.text()).toContain('匹配 88')
    expect(wrapper.text()).toContain('候选素材与段落意图匹配')
  })
})
