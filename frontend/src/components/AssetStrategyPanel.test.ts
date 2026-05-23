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

  it('shows provider type source and fallback evidence for multi-source assets', () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_mermaid',
            provider: 'mermaid',
            asset_type: 'diagram',
            title: 'AI 配图生成流程',
            storage_url: '/generated-assets/run_123/diagram.svg',
            metadata: {
              slot: {
                section_id: 'section_2',
                paragraph_index: 2,
              },
              strategy: {
                fallback_chain: ['mermaid', 'svg'],
                decision_reason: '段落包含流程说明，流程图更适合解释。',
              },
              candidate: {
                match_score: 91,
                selected_reason: '流程结构与段落步骤匹配。',
              },
              provider: {
                provider: 'mermaid',
                asset_type: 'diagram',
              },
              storage: {
                backend: 'local',
              },
            },
          },
        ],
      },
    })

    expect(wrapper.text()).toContain('Mermaid 图表 / 流程图 / local')
    expect(wrapper.text()).toContain('来源：系统生成')
    expect(wrapper.text()).toContain('降级链：mermaid → svg')
    expect(wrapper.text()).toContain('流程结构与段落步骤匹配')
  })

  it('shows new provider attribution and quality gate evidence', () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_unsplash',
            provider: 'unsplash',
            asset_type: 'image',
            title: 'AI 创作工作台真实照片',
            storage_url: '/generated-assets/run_123/unsplash.jpg',
            metadata: {
              slot: {
                section_id: 'section_3',
                paragraph_index: 1,
              },
              provider: {
                provider: 'unsplash',
                asset_type: 'image',
                source_url: 'https://unsplash.com/photos/abc',
              },
              storage: {
                backend: 'local',
              },
              attribution: {
                author_name: 'Unsplash Tester',
                license_title: 'Unsplash API Terms',
                attribution_required: true,
              },
              quality_gate: {
                passed: true,
                score: 87,
                reasons: ['段落核心实体匹配'],
                vision: {
                  passed: true,
                  score: 82,
                  reasons: ['视觉内容符合叙事角色'],
                },
              },
            },
          },
        ],
      },
    })

    expect(wrapper.text()).toContain('Unsplash 图库 / 图片 / local')
    expect(wrapper.text()).toContain('署名：Unsplash Tester')
    expect(wrapper.text()).toContain('质量门 87')
    expect(wrapper.text()).toContain('段落核心实体匹配')
    expect(wrapper.text()).toContain('Vision 82')
    expect(wrapper.text()).toContain('视觉内容符合叙事角色')
  })

  it('shows skipped slot evidence when low relevance blocks image insertion', () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'skip_asset_slot_3',
            provider: 'skip_slot',
            asset_type: 'skipped',
            title: '真实场景配图已跳过',
            metadata: {
              action: 'skip_slot',
              skip_reason: 'all_candidates_low_relevance',
              user_visible_message: '该段落没有找到足够相关的图片，已跳过以避免错图。',
              slot: {
                section_id: 'section_3',
                paragraph_index: 2,
              },
              strategy: {
                attempted_providers: ['pexels', 'unsplash', 'openai_image'],
              },
              quality_gate: {
                vision: {
                  passed: false,
                  score: 42,
                  generic_stock_risk: 'high',
                  reasons: ['图片主体与段落实体不匹配'],
                },
              },
            },
          },
        ],
      },
    })

    expect(wrapper.text()).toContain('真实场景配图已跳过')
    expect(wrapper.text()).toContain('已跳过低相关图片')
    expect(wrapper.text()).toContain('该段落没有找到足够相关的图片')
    expect(wrapper.text()).toContain('尝试来源：pexels → unsplash → openai_image')
    expect(wrapper.text()).toContain('泛图库风险：high')
  })

  it('emits asset revision actions from result controls', async () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_123',
            provider: 'svg',
            asset_type: 'svg',
            title: 'AI 创作流程图',
            storage_url: '/generated-assets/run_123/asset_slot_1.svg',
            metadata: {
              target_block_id: 'section_1_p1',
              paragraph_index: 1,
              caption: 'AI 创作流程图',
            },
          },
        ],
      },
    })

    await wrapper.find('[data-test="asset-replace-search"]').trigger('click')
    await wrapper.find('[data-test="asset-regenerate"]').trigger('click')
    await wrapper.find('[data-test="asset-detach"]').trigger('click')

    expect(wrapper.emitted('revise')).toEqual([
      [{ assetId: 'asset_123', action: 'replace_search' }],
      [{ assetId: 'asset_123', action: 'regenerate' }],
      [{ assetId: 'asset_123', action: 'detach' }],
    ])
  })

  it('filters visible assets by provider strategy card and resets to all assets', async () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_pexels',
            provider: 'pexels',
            asset_type: 'image',
            title: '真实办公照片',
            storage_url: '/generated-assets/run_123/pexels.jpg',
            metadata: {},
          },
          {
            id: 'asset_mermaid',
            provider: 'mermaid',
            asset_type: 'diagram',
            title: '流程图',
            storage_url: '/generated-assets/run_123/mermaid.svg',
            metadata: {},
          },
        ],
      },
    })

    expect(wrapper.findAll('[data-test="asset-result"]')).toHaveLength(2)

    await wrapper.find('[data-test="asset-provider-mermaid"]').trigger('click')

    const filteredResults = wrapper.findAll('[data-test="asset-result"]')
    expect(filteredResults).toHaveLength(1)
    expect(filteredResults[0].text()).toContain('流程图')
    expect(wrapper.find('[data-test="asset-provider-mermaid"]').classes()).toContain('is-active')

    await wrapper.find('[data-test="asset-filter-all"]').trigger('click')

    expect(wrapper.findAll('[data-test="asset-result"]')).toHaveLength(2)
  })

  it('explains when a selected provider has no assets in the current article', async () => {
    const wrapper = mount(AssetStrategyPanel, {
      props: {
        assets: [
          {
            id: 'asset_svg',
            provider: 'svg',
            asset_type: 'svg',
            title: 'SVG 概念图',
            storage_url: '/generated-assets/run_123/svg.svg',
            metadata: {},
          },
        ],
      },
    })

    await wrapper.find('[data-test="asset-provider-unsplash"]').trigger('click')

    expect(wrapper.findAll('[data-test="asset-result"]')).toHaveLength(0)
    expect(wrapper.text()).toContain('本篇暂未使用 Unsplash 图库')
  })
})
