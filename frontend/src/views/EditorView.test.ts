import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import EditorView from './EditorView.vue'
import { downloadArticleAssetPackage, getArticle, listArticleAssets } from '../api/articles'

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { articleId: 'article_123' } }),
}))

vi.mock('../api/articles', () => ({
  downloadArticleAssetPackage: vi.fn(),
  getArticle: vi.fn(),
  listArticleAssets: vi.fn(),
}))

vi.mock('../components/ArticleEditorPane.vue', () => ({
  default: {
    props: ['markdown'],
    template: '<article class="rendered-article"><h1>测试标题</h1><p>测试正文</p></article>',
  },
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<div><slot /></div>' },
}))

describe('EditorView export actions', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.mocked(getArticle).mockReset()
    vi.mocked(listArticleAssets).mockReset()
    vi.mocked(downloadArticleAssetPackage).mockReset()
    vi.mocked(getArticle).mockResolvedValue({
      id: 'article_123',
      title: '测试标题',
      topic: '测试选题',
      current_version_id: 'version_1',
      current_version: {
        id: 'version_1',
        version_no: 1,
        status: 'completed',
        content_markdown: '# 测试标题\n\n测试正文',
        content_json: null,
        created_at: '2026-05-22T00:00:00Z',
      },
      created_at: '2026-05-22T00:00:00Z',
      updated_at: '2026-05-22T00:00:00Z',
    })
    vi.mocked(listArticleAssets).mockResolvedValue([
      {
        id: 'asset_123',
        provider: 'svg',
        asset_type: 'svg',
        title: '测试素材',
        storage_url: '/generated-assets/run_1/asset.svg',
        metadata: { caption: '测试素材说明' },
      },
    ])
    vi.mocked(downloadArticleAssetPackage).mockResolvedValue(
      new Blob(['zip-bytes'], { type: 'application/zip' }),
    )
  })

  it('does not render the asset strategy side panel in the editor', async () => {
    const wrapper = mount(EditorView, {
      global: {
        stubs: {
          ElButton: { template: '<button type="button"><slot /></button>' },
        },
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('.asset-panel-stub').exists()).toBe(false)
  })

  it('copies rich text and downloads markdown and asset package from editor buttons', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    const createObjectURL = vi.fn(() => 'blob:editor-export')
    const revokeObjectURL = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', {
      value: createObjectURL,
      configurable: true,
    })
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: revokeObjectURL,
      configurable: true,
    })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    const wrapper = mount(EditorView, {
      global: {
        stubs: {
          ElButton: { template: '<button type="button"><slot /></button>' },
        },
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    await findButton(wrapper, '复制富文本').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('测试标题'))

    await findButton(wrapper, '导出 Markdown').trigger('click')
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(click).toHaveBeenCalledTimes(1)

    await findButton(wrapper, '素材包').trigger('click')
    await flushPromises()
    expect(downloadArticleAssetPackage).toHaveBeenCalledWith('article_123')
    expect(createObjectURL).toHaveBeenCalledTimes(2)
    expect(createObjectURL).toHaveBeenLastCalledWith(
      expect.objectContaining({ type: 'application/zip' }),
    )
    expect(click).toHaveBeenCalledTimes(2)
    expect(revokeObjectURL).toHaveBeenCalledTimes(2)
  })
})

function findButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll('button').find((item) => item.text().includes(text))
  expect(button, `button ${text} should exist`).toBeTruthy()
  return button!
}
