import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, inject, provide } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ArticleLibraryView from './ArticleLibraryView.vue'
import { archiveArticle, listArticles } from '../api/articles'
import type { ArticleListItem } from '../types/articles'

const tableRowKey = Symbol('tableRow')

vi.mock('../api/articles', () => ({
  archiveArticle: vi.fn(),
  listArticles: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

vi.mock('../components/StatusPill.vue', () => ({
  default: { template: '<span />' },
}))

describe('ArticleLibraryView', () => {
  beforeEach(() => {
    vi.mocked(listArticles).mockReset()
    vi.mocked(listArticles).mockResolvedValue({
      items: [],
      total: 0,
    })
    vi.mocked(archiveArticle).mockReset()
    vi.mocked(archiveArticle).mockResolvedValue({ id: 'article_123', status: 'archived' })
    vi.stubGlobal('confirm', vi.fn(() => true))
    vi.stubGlobal('alert', vi.fn())
  })

  it('keeps the article library header focused on refresh without a new creation entry', async () => {
    const wrapper = mount(ArticleLibraryView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const pageActions = wrapper.find('.page-actions')
    expect(pageActions.text()).toContain('刷新')
    expect(pageActions.text()).not.toContain('新建创作')
  })

  it('archives the selected article when the user clicks delete', async () => {
    vi.mocked(listArticles)
      .mockResolvedValueOnce({
        items: [articleItem()],
        total: 1,
      })
      .mockResolvedValueOnce({
        items: [],
        total: 0,
      })

    const wrapper = mount(ArticleLibraryView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    await wrapper.find('[data-test="article-delete-button"]').trigger('click')
    await flushPromises()

    expect(window.confirm).toHaveBeenCalledWith('确定删除这篇文章吗？删除后文章会进入已归档状态。')
    expect(archiveArticle).toHaveBeenCalledWith('article_123')
    expect(listArticles).toHaveBeenCalledTimes(2)
  })

  it('routes articles according to their lifecycle action and shows precise action labels', async () => {
    vi.mocked(listArticles).mockResolvedValue({
      items: [
        articleItem(),
        {
          ...articleItem(),
          id: 'article_outline',
          status: 'draft',
          latest_run_id: 'run_outline',
          latest_run_status: 'waiting_outline',
          display_status: '待定大纲',
          progress_percent: 25,
          action_kind: 'continue_outline',
          title: null,
        },
        {
          ...articleItem(),
          id: 'article_generating',
          status: 'generating',
          latest_run_id: 'run_generating',
          latest_run_status: 'generating_body',
          display_status: '正文生成中',
          progress_percent: 55,
          action_kind: 'view_progress',
          title: null,
        },
        {
          ...articleItem(),
          id: 'article_failed',
          status: 'generating',
          latest_run_id: 'run_failed',
          latest_run_status: 'failed',
          display_status: '生成失败',
          progress_percent: null,
          action_kind: 'view_failed',
          title: null,
        },
      ],
      total: 4,
    })

    const wrapper = mount(ArticleLibraryView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const links = wrapper.findAll('a').map((link) => link.attributes('href'))
    expect(links).toContain('/workspace/runs/run_123')
    expect(links).toContain('/workspace/runs/run_outline')
    expect(links).toContain('/workspace/runs/run_generating')
    expect(links).toContain('/workspace/runs/run_failed')
    expect(links).not.toContain('/workspace/articles/article_123')
    expect(links).not.toContain('/editor/article_123')
    expect(wrapper.text()).toContain('继续选择')
    expect(wrapper.text()).toContain('进度')
    expect(wrapper.text()).toContain('查看问题')
    expect(wrapper.text()).toContain('待定大纲')
    expect(wrapper.text()).toContain('正文生成中')
    expect(wrapper.text()).toContain('生成失败')
  })
})

function articleItem(): ArticleListItem {
  return {
    id: 'article_123',
    title: 'AI 如何重塑个人知识管理',
    topic: 'AI 如何改变个人知识管理',
    status: 'completed',
    current_version_id: 'version_123',
    latest_run_id: 'run_123',
    latest_run_status: 'completed',
    display_status: '已完成',
    progress_percent: 100,
    action_kind: 'edit',
    asset_count: 2,
    updated_at: '2026-05-23T00:00:00Z',
  }
}

function elementStubs() {
  return {
    RouterLink: {
      props: ['to'],
      template: '<a :href="typeof to === \'string\' ? to : to.path"><slot /></a>',
    },
    ElButton: {
      props: ['loading'],
      template: '<button type="button" :disabled="loading"><slot /></button>',
    },
    ElInput: { template: '<input />' },
    ElOption: { template: '<option />' },
    ElSelect: { template: '<select><slot /></select>' },
    ElTable: defineComponent({
      props: ['data'],
      setup(props, { slots }) {
        return () =>
          h(
            'section',
            props.data.map((row: ArticleListItem) =>
              h(TableRowProvider, { key: row.id, row }, () => slots.default?.()),
            ),
          )
      },
    }),
    ElTableColumn: defineComponent({
      props: ['prop', 'label'],
      setup(props, { slots }) {
        const row = inject<ArticleListItem>(tableRowKey)
        return () =>
          h('div', slots.default ? slots.default({ row }) : props.prop && row ? String(row[props.prop]) : '')
      },
    }),
  }
}

const TableRowProvider = defineComponent({
  props: {
    row: { type: Object, required: true },
  },
  setup(props, { slots }) {
    provide(tableRowKey, props.row as ArticleListItem)
    return () => h('article', slots.default?.())
  },
})
