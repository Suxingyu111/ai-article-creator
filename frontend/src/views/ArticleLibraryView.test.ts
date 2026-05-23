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
})

function articleItem(): ArticleListItem {
  return {
    id: 'article_123',
    title: 'AI 如何重塑个人知识管理',
    topic: 'AI 如何改变个人知识管理',
    status: 'completed',
    current_version_id: 'version_123',
    latest_run_id: 'run_123',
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
