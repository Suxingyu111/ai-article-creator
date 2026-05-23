import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WorkspaceView from './WorkspaceView.vue'
import { createArticleRun, getArticleRun } from '../api/articleRuns'
import { downloadArticleAssetPackage, getArticle, listArticleAssets } from '../api/articles'
import { loadMembership } from '../api/billing'
import { loadSession } from '../api/auth'
import { useAuthStore } from '../stores/auth'

const replace = vi.fn()
const routeState = vi.hoisted(() => ({
  name: 'workspace' as string,
  params: {} as Record<string, string>,
  query: { topic: 'AI 如何改变个人知识管理' } as Record<string, string>,
}))
const allVisualProviders = [
  'pexels',
  'unsplash',
  'pixabay',
  'openverse',
  'nano_banana',
  'openai_image',
  'mermaid',
  'iconify',
  'local_meme_template',
  'imgflip',
  'giphy',
  'bing_meme',
  'svg',
]
const freeVisualProviders = ['pexels', 'openverse', 'mermaid', 'iconify', 'svg']

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ replace }),
}))

vi.mock('../api/articleRuns', async () => {
  const actual = await vi.importActual<typeof import('../api/articleRuns')>('../api/articleRuns')
  return {
    ...actual,
    createArticleRun: vi.fn(),
    getArticleRun: vi.fn(),
    articleRunEventsUrl: vi.fn(() => '/api/articles/runs/run_123/events?follow=true'),
  }
})

vi.mock('../api/billing', () => ({
  loadMembership: vi.fn(),
}))

vi.mock('../api/articles', () => ({
  downloadArticleAssetPackage: vi.fn(),
  getArticle: vi.fn(),
  listArticleAssets: vi.fn(),
}))

vi.mock('../api/auth', () => ({
  loadSession: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

vi.mock('../components/AgentTimeline.vue', () => ({
  default: {
    props: ['events'],
    template:
      '<section data-test="agent-timeline" :data-event-count="events.length">{{ events.map((event) => `${event.event}:${event.data.agent_name || event.data.score || ""}`).join("|") }}</section>',
  },
}))

vi.mock('../components/ArticleEditorPane.vue', () => ({
  default: {
    props: ['markdown', 'articleId', 'versionId'],
    template:
      '<article data-test="article-editor" :data-article-id="articleId" :data-version-id="versionId">{{ markdown }}</article>',
  },
}))

vi.mock('../components/AssetStrategyPanel.vue', () => ({
  default: { template: '<aside data-test="asset-panel" />' },
}))

vi.mock('../components/EditorialQualityPanel.vue', () => ({
  default: { template: '<aside data-test="quality-panel" />' },
}))

describe('WorkspaceView creation entry', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    useAuthStore().authenticated = true
    replace.mockReset()
    routeState.name = 'workspace'
    routeState.params = {}
    routeState.query = { topic: 'AI 如何改变个人知识管理' }
    vi.mocked(loadSession).mockResolvedValue({ authenticated: false, entitlements: [], quotas: {} })
    vi.mocked(loadMembership).mockResolvedValue({
      tier: 'vip',
      plan: 'vip',
      billing_cycle: 'monthly',
      status: 'active',
      unlimited_usage: false,
      current_period_end: null,
      source: 'stripe',
      entitlements: [],
      allowed_providers: allVisualProviders,
      quotas: {},
    })
    vi.mocked(createArticleRun).mockReset()
    vi.mocked(createArticleRun).mockResolvedValue({
      run_id: 'run_123',
      article_id: 'article_123',
      status: 'created',
      events_url: '/api/articles/runs/run_123/events?follow=true',
    })
    vi.mocked(getArticleRun).mockReset()
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_123',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: null,
      status: 'running',
      input: {
        topic: 'AI 如何改变个人知识管理',
        audience: '中文自媒体读者',
        tone: '专业但易懂',
        article_style: 'default',
        target_platform: 'wechat_longform',
        expected_length: 3000,
        visual_preference: ['pexels', 'mermaid', 'iconify', 'svg'],
        hitl_mode: 'required',
        asset_plan_review: false,
      },
      selected_title: null,
      approved_outline: null,
      started_at: null,
      completed_at: null,
      created_at: '2026-05-22T00:00:00Z',
      updated_at: '2026-05-22T00:00:00Z',
      error_code: null,
      error_message: null,
    })
    vi.mocked(getArticle).mockReset()
    vi.mocked(getArticle).mockResolvedValue(articleDetail())
    vi.mocked(listArticleAssets).mockReset()
    vi.mocked(listArticleAssets).mockResolvedValue([articleAsset()])
    vi.mocked(downloadArticleAssetPackage).mockReset()
    vi.mocked(downloadArticleAssetPackage).mockResolvedValue(
      new Blob(['zip-bytes'], { type: 'application/zip' }),
    )
    FakeEventSource.created = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })

  it('prefills the creation form from the home topic and switches to a run after creation', async () => {
    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const topicInput = wrapper.find('[data-test="workspace-topic-input"]')
    expect(wrapper.find('.workspace-start__intro').text()).not.toContain('Creation Workspace')
    expect(wrapper.find('.workspace-start__intro h2').text()).toBe('创作新文章')
    expect(wrapper.find('.creation-panel .page-header').exists()).toBe(false)
    expect(wrapper.find('.creation-panel').text()).not.toContain('Creative Brief')
    expect(wrapper.find('.creation-panel').text()).not.toContain('创作设定')
    expect(wrapper.find('.creation-panel').text()).not.toContain('自动闭环')
    const visibleFormLabels = wrapper.findAll('.form-item-label').map((label) => label.text())
    expect(visibleFormLabels).not.toContain('选题')
    expect(visibleFormLabels).not.toContain('目标读者')
    expect(visibleFormLabels).not.toContain('自定义语气补充')
    expect(visibleFormLabels).not.toContain('发布平台')
    expect(visibleFormLabels).not.toContain('期望字数')
    expect(visibleFormLabels).not.toContain('确认模式')
    expect(wrapper.find('.creation-panel').text()).not.toContain('中文自媒体读者')
    expect(wrapper.find('.creation-panel').text()).not.toContain('专业但易懂')
    expect(wrapper.find('.creation-panel').text()).not.toContain('公众号长文')
    expect(wrapper.find('.creation-panel').text()).not.toContain('3000')
    expect(wrapper.find('.creation-panel').text()).not.toContain('自动生成完整文章')
    expect(wrapper.find('.creation-panel').text()).not.toContain('标题和大纲需确认')
    expect(topicInput.element.tagName).toBe('TEXTAREA')
    expect(topicInput.attributes('placeholder')).toBe(
      '请输入您想创作的文章选题，例如：2026年AI如何改变工作方式',
    )
    expect((topicInput.element as HTMLTextAreaElement).value).toBe('AI 如何改变个人知识管理')
    const styleOptions = wrapper.find('.style-option-grid')
    expect(styleOptions.text()).toContain('默认智能风格')
    expect(styleOptions.findAll('small')).toHaveLength(0)
    expect(styleOptions.text()).not.toContain('自动平衡专业性、可读性和行动建议')
    expect(styleOptions.text()).not.toContain('适合教程、工具、效率和运营方法')
    expect(wrapper.find('[data-test="quota-panel"]').exists()).toBe(false)

    await wrapper.find('[data-test="workspace-create-button"]').trigger('click')
    await flushPromises()

      expect(createArticleRun).toHaveBeenCalledWith(
        expect.objectContaining({
          topic: 'AI 如何改变个人知识管理',
          audience: null,
          tone: null,
          visual_preference: allVisualProviders,
          hitl_mode: 'required',
        }),
      )
    expect(vi.mocked(createArticleRun).mock.calls[0]?.[0]).not.toHaveProperty('target_platform')
    expect(vi.mocked(createArticleRun).mock.calls[0]?.[0]).not.toHaveProperty('expected_length')
    expect(getArticleRun).not.toHaveBeenCalled()
    expect(FakeEventSource.created).toHaveLength(0)
    expect(replace).toHaveBeenCalledWith('/workspace/runs/run_123')
  })

  it('orders visual providers by free membership and submits only selectable sources', async () => {
    vi.mocked(loadMembership).mockResolvedValue({
      tier: 'free',
      plan: 'free',
      billing_cycle: null,
      status: 'active',
      unlimited_usage: false,
      current_period_end: null,
      source: 'free',
      entitlements: [],
      allowed_providers: freeVisualProviders,
      quotas: {},
    })
    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const visualOptions = wrapper.findAll('[data-test="visual-provider-option"]')
    expect(visualOptions).toHaveLength(allVisualProviders.length)
    expect(visualOptions.slice(0, freeVisualProviders.length).map((option) => option.text())).toEqual([
      'Pexels 图库',
      'Openverse 开放素材',
      'Mermaid 图表',
      'Iconify 图标',
      'SVG 概念图',
    ])
    expect(visualOptions[freeVisualProviders.length].classes()).toContain('is-disabled-provider')
    expect(visualOptions[freeVisualProviders.length].text()).toContain('VIP')
    expect(visualOptions[freeVisualProviders.length].find('input').attributes()).toHaveProperty(
      'disabled',
    )
    expect(wrapper.find('[data-test="visual-select-all"]').text()).toContain('全选可用来源')

    await wrapper.find('[data-test="workspace-create-button"]').trigger('click')
    await flushPromises()

    expect(createArticleRun).toHaveBeenCalledWith(
      expect.objectContaining({
        topic: 'AI 如何改变个人知识管理',
        visual_preference: freeVisualProviders,
      }),
    )
  })

  it('offers a VIP select-all control for every visual provider', async () => {
    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-test="visual-select-all"]').text()).toContain('全选全部来源')
    expect(wrapper.findAll('.is-disabled-provider')).toHaveLength(0)

    await wrapper.find('[data-test="workspace-create-button"]').trigger('click')
    await flushPromises()

    expect(createArticleRun).toHaveBeenCalledWith(
      expect.objectContaining({
        visual_preference: allVisualProviders,
      }),
    )
  })

  it('keeps the topic empty on direct workspace entry so the writing prompt is visible', async () => {
    routeState.query = {}

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const topicInput = wrapper.find('[data-test="workspace-topic-input"]')
    expect((topicInput.element as HTMLTextAreaElement).value).toBe('')
    expect(topicInput.attributes('placeholder')).toBe(
      '请输入您想创作的文章选题，例如：2026年AI如何改变工作方式',
    )
  })

  it('loads the completed article in the workspace instead of showing title and outline decisions', async () => {
    routeState.name = 'workspace-run'
    routeState.params = { runId: 'run_done' }
    routeState.query = {}
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_done',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: 'AI 如何重塑个人知识管理',
      status: 'completed',
      input: {
        topic: 'AI 如何改变个人知识管理',
        article_style: 'default',
        visual_preference: ['svg'],
        hitl_mode: 'required',
        asset_plan_review: false,
      },
      selected_title: 'AI 如何重塑个人知识管理',
      approved_outline: null,
      started_at: '2026-05-23T00:00:00Z',
      completed_at: '2026-05-23T00:03:00Z',
      created_at: '2026-05-23T00:00:00Z',
      updated_at: '2026-05-23T00:03:00Z',
      error_code: null,
      error_message: null,
    })

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(getArticle).toHaveBeenCalledWith('article_123')
    expect(listArticleAssets).toHaveBeenCalledWith('article_123')
    expect(FakeEventSource.created).toHaveLength(0)
    expect(wrapper.text()).toContain('AI 如何重塑个人知识管理')
    expect(wrapper.text()).toContain('复制富文本')
    expect(wrapper.text()).toContain('导出 Markdown')
    expect(wrapper.text()).toContain('素材包')
    expect(wrapper.text()).not.toContain('标题确认')
    expect(wrapper.text()).not.toContain('大纲编辑')
    expect(wrapper.text()).not.toContain('进入编辑器')
    expect(wrapper.find('[data-test="agent-timeline"]').text()).toContain(
      'agent.completed:title_agent',
    )
    expect(wrapper.find('[data-test="article-editor"]').text()).toContain('完整图文正文')
    expect(wrapper.find('[data-test="article-editor"]').attributes('data-article-id')).toBe('article_123')
    expect(wrapper.find('[data-test="article-editor"]').attributes('data-version-id')).toBe('version_123')
  })

  it('opens article routes as read-only editor context without loading run progress', async () => {
    routeState.name = 'workspace-article'
    routeState.params = { articleId: 'article_123' }
    routeState.query = {}
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_done',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: 'AI 如何重塑个人知识管理',
      status: 'completed',
      input: {
        topic: 'AI 如何改变个人知识管理',
        article_style: 'default',
        visual_preference: ['svg'],
        hitl_mode: 'auto',
        asset_plan_review: false,
      },
      selected_title: 'AI 如何重塑个人知识管理',
      approved_outline: null,
      started_at: '2026-05-23T00:00:00Z',
      completed_at: '2026-05-23T00:03:00Z',
      created_at: '2026-05-23T00:00:00Z',
      updated_at: '2026-05-23T00:03:00Z',
      error_code: null,
      error_message: null,
    })

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(getArticle).toHaveBeenCalledWith('article_123')
    expect(getArticleRun).not.toHaveBeenCalled()
    expect(FakeEventSource.created).toHaveLength(0)
    expect(wrapper.text()).toContain('复制富文本')
    expect(wrapper.text()).not.toContain('标题确认')
    expect(wrapper.find('.left-rail').exists()).toBe(false)
    expect(wrapper.find('.right-rail').exists()).toBe(false)
    expect(wrapper.find('[data-test="article-editor"]').attributes('data-article-id')).toBe('article_123')
  })

  it('shows only the title step while title generation is the current step', async () => {
    routeState.name = 'workspace-run'
    routeState.params = { runId: 'run_123' }
    routeState.query = {}
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_123',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: null,
      status: 'running',
      input: {
        topic: 'AI 如何改变个人知识管理',
        article_style: 'default',
        visual_preference: ['svg'],
        hitl_mode: 'required',
        asset_plan_review: false,
      },
      selected_title: null,
      approved_outline: null,
      started_at: '2026-05-23T00:00:00Z',
      completed_at: null,
      created_at: '2026-05-23T00:00:00Z',
      updated_at: '2026-05-23T00:00:00Z',
      error_code: null,
      error_message: null,
    })

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-test="title-step-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="title-step-panel"]').classes()).toContain('is-current-step')
    expect(wrapper.find('[data-test="title-step-panel"]').text()).toContain('正在生成标题候选')
    expect(wrapper.find('[data-test="outline-step-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="body-step-panel"]').exists()).toBe(false)
  })

  it('shows the outline step after title confirmation without keeping the title panel visible', async () => {
    routeState.name = 'workspace-run'
    routeState.params = { runId: 'run_outline' }
    routeState.query = {}
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_outline',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: 'AI 如何重塑个人知识管理',
      status: 'waiting_outline',
      input: {
        topic: 'AI 如何改变个人知识管理',
        article_style: 'default',
        visual_preference: ['svg'],
        hitl_mode: 'required',
        asset_plan_review: false,
      },
      selected_title: 'AI 如何重塑个人知识管理',
      approved_outline: null,
      started_at: '2026-05-23T00:00:00Z',
      completed_at: null,
      created_at: '2026-05-23T00:00:00Z',
      updated_at: '2026-05-23T00:01:00Z',
      error_code: null,
      error_message: null,
    })

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-test="title-step-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="outline-step-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="outline-step-panel"]').classes()).toContain('is-current-step')
    expect(wrapper.find('[data-test="outline-step-panel"]').text()).toContain('等待你确认大纲')
    expect(wrapper.find('[data-test="body-step-panel"]').exists()).toBe(false)
  })

  it('shows only the body step after the outline has been confirmed', async () => {
    routeState.name = 'workspace-run'
    routeState.params = { runId: 'run_body' }
    routeState.query = {}
    vi.mocked(getArticleRun).mockResolvedValue({
      run_id: 'run_body',
      article_id: 'article_123',
      topic: 'AI 如何改变个人知识管理',
      title: 'AI 如何重塑个人知识管理',
      status: 'generating_body',
      input: {
        topic: 'AI 如何改变个人知识管理',
        article_style: 'default',
        visual_preference: ['svg'],
        hitl_mode: 'required',
        asset_plan_review: false,
      },
      selected_title: 'AI 如何重塑个人知识管理',
      approved_outline: [
        {
          title: '从信息收藏到行动闭环',
          goal: '解释知识管理变化',
          expected_words: 800,
        },
      ],
      started_at: '2026-05-23T00:00:00Z',
      completed_at: null,
      created_at: '2026-05-23T00:00:00Z',
      updated_at: '2026-05-23T00:02:00Z',
      error_code: null,
      error_message: null,
    })

    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-test="title-step-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="outline-step-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="body-step-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="body-step-panel"]').classes()).toContain('is-current-step')
    expect(wrapper.find('[data-test="body-step-panel"]').text()).toContain('正在生成正文')
  })

  it('shows a fresh creation page when entering the workspace route even if a previous run is cached', async () => {
    routeState.name = 'workspace-run'
    routeState.params = { runId: 'run_cached' }
    routeState.query = {}
    const firstWrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()
    firstWrapper.unmount()

    routeState.name = 'workspace'
    routeState.params = {}
    routeState.query = {}
    const wrapper = mount(WorkspaceView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('.workspace-start__intro h2').text()).toBe('创作新文章')
    expect(wrapper.text()).not.toContain('标题确认')
    expect(wrapper.text()).not.toContain('正文流式生成')
    expect(FakeEventSource.created).toHaveLength(1)
  })
})

class FakeEventSource {
  static created: string[] = []
  onmessage: ((message: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  constructor(url: string) {
    FakeEventSource.created.push(url)
  }
  addEventListener = vi.fn()
  close = vi.fn()
}

function articleDetail() {
  return {
    id: 'article_123',
    title: 'AI 如何重塑个人知识管理',
    topic: 'AI 如何改变个人知识管理',
    status: 'completed' as const,
    current_version_id: 'version_123',
    current_version: {
      id: 'version_123',
      article_id: 'article_123',
      version_no: 1,
      title: 'AI 如何重塑个人知识管理',
      outline: null,
      content_json: {
        type: 'document',
        editorial_quality: {
          stage: 'final',
          passed: true,
          score: 88,
          issue_codes: ['example_missing'],
          dimension_scores: {
            title: 91,
            outline: 72,
            body: 90,
            facts: 100,
            visuals: 90,
            reader_experience: 90,
          },
          metrics: {
            unresolved_high_risk_count: 0,
          },
        },
        editorial_style: {
          id: 'default',
          label: '默认智能风格',
          version: 'style_v1',
          source: 'default',
        },
      },
      content_markdown:
        '# AI 如何重塑个人知识管理\n\n完整图文正文\n\n![知识管理配图](/generated-assets/run_done/asset.svg)',
      status: 'completed' as const,
      created_by: 'system',
      created_at: '2026-05-23T00:03:00Z',
    },
    latest_run_id: 'run_done',
    asset_count: 1,
    created_at: '2026-05-23T00:00:00Z',
    updated_at: '2026-05-23T00:03:00Z',
  }
}

function articleAsset() {
  return {
    id: 'asset_123',
    article_id: 'article_123',
    run_id: 'run_done',
    provider: 'svg',
    asset_type: 'svg',
    title: '知识管理配图',
    prompt: 'knowledge management',
    source_url: null,
    storage_url: '/generated-assets/run_done/asset.svg',
    metadata: { caption: '知识管理配图' },
    created_at: '2026-05-23T00:03:00Z',
  }
}

function elementStubs() {
  return {
    RouterLink: {
      props: ['to'],
      template: '<a :href="typeof to === \'string\' ? to : to.path"><slot /></a>',
    },
    ElButton: {
      props: ['disabled', 'loading'],
      template: '<button type="button" :disabled="disabled || loading"><slot /></button>',
    },
    ElCheckbox: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      template: '<label><input type="checkbox" :checked="modelValue" @change="$emit(\'update:modelValue\', $event.target.checked)" /><slot /></label>',
    },
    ElCheckboxButton: {
      props: ['value', 'disabled'],
      template: '<label><input type="checkbox" :value="value" :disabled="disabled" /><slot /></label>',
    },
    ElCheckboxGroup: { template: '<div><slot /></div>' },
    ElEmpty: { template: '<div />' },
    ElForm: { template: '<form @submit.prevent><slot /></form>' },
    ElFormItem: {
      props: ['label'],
      template:
        '<label><span v-if="label" class="form-item-label">{{ label }}</span><slot /></label>',
    },
    ElIcon: { template: '<span><slot /></span>' },
    ElInput: {
      props: ['modelValue', 'placeholder', 'rows', 'type'],
      emits: ['update:modelValue'],
      template:
        '<textarea v-if="type === \'textarea\'" :value="modelValue" :placeholder="placeholder" :rows="rows" @input="$emit(\'update:modelValue\', $event.target.value)" />' +
        '<input v-else :value="modelValue" :placeholder="placeholder" @input="$emit(\'update:modelValue\', $event.target.value)" />',
    },
    ElInputNumber: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      template:
        '<input type="number" :value="modelValue" @input="$emit(\'update:modelValue\', Number($event.target.value))" />',
    },
    ElOption: { template: '<option><slot /></option>' },
    ElRadio: { template: '<label><slot /></label>' },
    ElRadioButton: { template: '<button type="button"><slot /></button>' },
    ElRadioGroup: { template: '<div><slot /></div>' },
    ElSelect: { template: '<select><slot /></select>' },
    ElSwitch: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      template: '<input type="checkbox" :checked="modelValue" @change="$emit(\'update:modelValue\', $event.target.checked)" />',
    },
    ElTag: { template: '<span><slot /></span>' },
  }
}
