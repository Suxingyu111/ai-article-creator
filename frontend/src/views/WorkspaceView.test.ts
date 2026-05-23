import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WorkspaceView from './WorkspaceView.vue'
import { createArticleRun, getArticleRun } from '../api/articleRuns'
import { loadMembership } from '../api/billing'
import { loadSession } from '../api/auth'

const replace = vi.fn()
const routeState = vi.hoisted(() => ({
  params: {} as Record<string, string>,
  query: { topic: 'AI 如何改变个人知识管理' } as Record<string, string>,
}))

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

vi.mock('../api/auth', () => ({
  loadSession: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

vi.mock('../components/AgentTimeline.vue', () => ({
  default: { template: '<section data-test="agent-timeline" />' },
}))

vi.mock('../components/ArticleEditorPane.vue', () => ({
  default: { props: ['markdown'], template: '<article data-test="article-editor">{{ markdown }}</article>' },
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
    replace.mockReset()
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
      allowed_providers: ['pexels', 'mermaid', 'iconify', 'svg'],
      quotas: {},
    })
    vi.mocked(createArticleRun).mockResolvedValue({
      run_id: 'run_123',
      article_id: 'article_123',
      status: 'created',
      events_url: '/api/articles/runs/run_123/events?follow=true',
    })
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
        hitl_mode: 'auto',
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
        hitl_mode: 'required',
      }),
    )
    expect(vi.mocked(createArticleRun).mock.calls[0]?.[0]).not.toHaveProperty('target_platform')
    expect(vi.mocked(createArticleRun).mock.calls[0]?.[0]).not.toHaveProperty('expected_length')
    expect(replace).toHaveBeenCalledWith('/workspace/run_123')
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
})

class FakeEventSource {
  onmessage: ((message: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  addEventListener = vi.fn()
  close = vi.fn()
}

function elementStubs() {
  return {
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
