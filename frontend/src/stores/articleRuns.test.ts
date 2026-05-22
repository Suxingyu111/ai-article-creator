import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { useArticleRunsStore } from './articleRuns'
import type { ArticleRunEvent, VisualAssetPlanSlot } from '../types/articleRuns'

describe('articleRuns store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('defaults incoming asset review slots to enabled so users can disable them', () => {
    const store = useArticleRunsStore()
    const slot = createSlot({ enabled: undefined })

    store.applyRunEvent(createEvent('asset.plan.review_required', { slots: [slot] }))

    expect(store.assetPlanSlots).toHaveLength(1)
    expect(store.assetPlanSlots[0].enabled).toBe(true)
  })

  it('preserves explicit disabled slots from asset plan events', () => {
    const store = useArticleRunsStore()
    const slot = createSlot({ enabled: false })

    store.applyRunEvent(createEvent('asset.plan.created', { slots: [slot] }))

    expect(store.assetPlanSlots[0].enabled).toBe(false)
  })

  it('records editorial quality events for the workspace quality panel', () => {
    const store = useArticleRunsStore()

    store.applyRunEvent(createEvent('editorial.title.checked', { passed: true, score: 86 }))
    store.applyRunEvent(createEvent('asset.vision.checked', { passed: true, score: 82 }))

    expect(store.editorialQualityEvents.map((event) => event.event)).toEqual([
      'editorial.title.checked',
      'asset.vision.checked',
    ])
  })

  it('records resolved article style events for workspace display', () => {
    const store = useArticleRunsStore()

    store.applyRunEvent(
      createEvent('editorial.style.resolved', {
        article_style: 'practical_guide',
        style_label: '实用方法型',
        style_version: 'style_v1',
        style_source: 'user_selected',
      }),
    )

    expect(store.resolvedArticleStyle).toEqual({
      id: 'practical_guide',
      label: '实用方法型',
      version: 'style_v1',
      source: 'user_selected',
    })
    expect(store.editorialQualityEvents.map((event) => event.event)).toContain(
      'editorial.style.resolved',
    )
  })
})

function createEvent(event: string, data: Record<string, unknown>): ArticleRunEvent {
  return {
    id: `evt_${event}`,
    run_id: 'run_123',
    event,
    sequence: 1,
    created_at: '2026-05-21T00:00:00Z',
    data,
  }
}

function createSlot(overrides: Partial<VisualAssetPlanSlot> = {}): VisualAssetPlanSlot {
  return {
    slot_id: 'asset_slot_1',
    section_id: 'section_1',
    target_block_id: 'section_1_p1',
    paragraph_index: 1,
    anchor_hash: 'hash_1',
    paragraph_excerpt: '正文段落',
    visual_intent: '展示知识管理行动闭环',
    visual_type: 'real_photo',
    placement_kind: 'inline',
    insertion_rule: 'after_paragraph',
    search_queries: ['AI knowledge management'],
    generation_prompt: 'AI knowledge management workspace',
    negative_prompt: null,
    alt_text: '知识管理行动闭环',
    caption: '知识管理行动闭环示意图',
    provider_preference: ['svg'],
    aspect_ratio: '16:9',
    must_include: [],
    must_avoid: [],
    format_preference: [],
    license_policy: null,
    publish_context: null,
    match_threshold: 75,
    priority: 1,
    intent_tags: [],
    risk_level: 'low',
    style_preset: null,
    provider_constraints: {},
    ...overrides,
  }
}
