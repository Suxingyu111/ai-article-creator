import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ArticleEditorPane from './ArticleEditorPane.vue'
import { applyArticleAssistantAction, createArticleAssistantAction } from '../api/articles'
import { useAuthStore } from '../stores/auth'

vi.mock('../api/articles', () => ({
  createArticleAssistantAction: vi.fn(),
  applyArticleAssistantAction: vi.fn(),
}))

describe('ArticleEditorPane', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  function preparePinia(entitlements: string[] = []) {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.authenticated = true
    auth.entitlements = entitlements
    return pinia
  }

  it('starts with a blank editor instead of preset article copy when no markdown is provided', async () => {
    const pinia = preparePinia()
    const wrapper = mount(ArticleEditorPane, {
      props: {
        markdown: '',
      },
      global: { plugins: [pinia] },
    })
    await flushPromises()

    expect(wrapper.find('.rendered-article').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('AI 如何重塑个人知识管理')
    expect(wrapper.html()).not.toContain('当收藏夹越来越像仓库')
    expect(wrapper.html()).not.toContain('首版编辑器以 Tiptap JSON')
    expect(wrapper.html()).not.toContain('从信息收集到任务闭环')
  })

  it('renders markdown images inline after the related paragraph', () => {
    const pinia = preparePinia()
    const wrapper = mount(ArticleEditorPane, {
      props: {
        markdown: [
          '# 深圳科技创新地标',
          '',
          '## 深圳科技建筑',
          '',
          '腾讯滨海大厦通过连桥和开放空间，把办公、交流和城市界面连接起来。',
          '',
          '<!-- asset-slot:asset_slot_1 asset-id:asset_123 section:section_1 block:section_1_p1 -->',
          '![深圳现代科技建筑外观](/generated-assets/run_123/asset_slot_1.jpg)',
          '',
          '*现代建筑强化了本段关于深圳科技创新氛围的表达。*',
          '',
          '## 深圳湾公园',
          '',
          '海滨栈道让城市和自然形成柔和过渡。',
        ].join('\n'),
      },
      global: { plugins: [pinia] },
    })

    const rendered = wrapper.find('.rendered-article')
    expect(rendered.exists()).toBe(true)
    const paragraph = rendered.find('[data-block-type="paragraph"]')
    const figure = rendered.find('figure.article-inline-image')
    const nextHeading = rendered.findAll('h2')[1]

    expect(paragraph.text()).toContain('腾讯滨海大厦')
    expect(figure.find('img').attributes('src')).toBe(
      '/generated-assets/run_123/asset_slot_1.jpg',
    )
    expect(figure.text()).toContain('现代建筑强化')
    expect(
      paragraph.element.compareDocumentPosition(figure.element)
      & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(
      figure.element.compareDocumentPosition(nextHeading.element)
      & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })

  it('creates and applies an AI assistant suggestion for a selected paragraph', async () => {
    const pinia = preparePinia(['ai_edit_assistant'])
    vi.mocked(createArticleAssistantAction).mockResolvedValue({
      suggestion_id: 'assist_123',
      article_id: 'article_123',
      version_id: null,
      action: 'optimize',
      status: 'ready',
      original_text: '真正稀缺的已经不是信息，而是行动能力。',
      suggested_text: '真正重要的不是占有更多信息，而是把信息转化为可执行的行动。',
      change_summary: '优化表达清晰度。',
      patch: { operation: 'replace_selection', block_ids: ['block_1'] },
      risk_flags: [],
      usage: { model: 'local-assistant-fallback' },
    })
    vi.mocked(applyArticleAssistantAction).mockResolvedValue({
      article_id: 'article_123',
      version_id: 'version_2',
      version_no: 2,
      status: 'completed',
    })
    const wrapper = mount(ArticleEditorPane, {
      props: {
        articleId: 'article_123',
        versionId: null,
        markdown: '真正稀缺的已经不是信息，而是行动能力。',
      },
      global: { plugins: [pinia] },
    })

    await wrapper.find('[data-block-type="paragraph"]').trigger('click')
    await wrapper.find('[data-test="assistant-optimize"]').trigger('click')
    await flushPromises()

    expect(createArticleAssistantAction).toHaveBeenCalledWith('article_123', {
      version_id: null,
      action: 'optimize',
      selection: expect.objectContaining({
        text: '真正稀缺的已经不是信息，而是行动能力。',
      }),
      instruction: null,
      tone: null,
      output_mode: 'suggestion',
    })
    expect(wrapper.text()).toContain('真正重要的不是占有更多信息')
    expect(wrapper.text()).toContain('待确认修改')
    expect(wrapper.text()).toContain('原文')
    expect(wrapper.text()).toContain('建议')
    expect(wrapper.text()).toContain('确认应用并保存新版本')

    await wrapper.find('[data-test="assistant-apply"]').trigger('click')
    await flushPromises()

    expect(applyArticleAssistantAction).toHaveBeenCalledWith('article_123', 'assist_123', {
      base_version_id: null,
      content_markdown: '真正重要的不是占有更多信息，而是把信息转化为可执行的行动。',
      content_json: expect.objectContaining({ type: 'markdown' }),
    })
    expect(wrapper.text()).toContain('真正重要的不是占有更多信息')
  })

  it('keeps assistant action buttons clickable and warns before a paragraph is selected', async () => {
    const pinia = preparePinia(['ai_edit_assistant'])
    const wrapper = mount(ArticleEditorPane, {
      props: {
        articleId: 'article_123',
        versionId: null,
        markdown: '真正稀缺的已经不是信息，而是行动能力。',
      },
      global: { plugins: [pinia] },
    })

    expect(wrapper.find('[data-test="assistant-shorten"]').attributes('disabled')).toBeUndefined()

    await wrapper.find('[data-test="assistant-shorten"]').trigger('click')
    await flushPromises()

    expect(createArticleAssistantAction).not.toHaveBeenCalled()
  })

  it('lets the user reject an AI suggestion without changing markdown or saving a version', async () => {
    const pinia = preparePinia(['ai_edit_assistant'])
    vi.mocked(createArticleAssistantAction).mockResolvedValue({
      suggestion_id: 'assist_reject',
      article_id: 'article_123',
      version_id: null,
      action: 'shorten',
      status: 'ready',
      original_text: '真正稀缺的已经不是信息，而是行动能力。',
      suggested_text: '重要的是行动能力。',
      change_summary: '压缩表达。',
      patch: { operation: 'replace_selection', block_ids: ['block_1'] },
      risk_flags: [],
      usage: { model: 'local-assistant-fallback' },
    })
    const wrapper = mount(ArticleEditorPane, {
      props: {
        articleId: 'article_123',
        versionId: null,
        markdown: '真正稀缺的已经不是信息，而是行动能力。',
      },
      global: { plugins: [pinia] },
    })

    await wrapper.find('[data-block-type="paragraph"]').trigger('click')
    await wrapper.find('[data-test="assistant-shorten"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="assistant-reject"]').trigger('click')
    await flushPromises()

    expect(applyArticleAssistantAction).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('真正稀缺的已经不是信息，而是行动能力。')
    expect(wrapper.text()).not.toContain('待确认修改')
  })
})
