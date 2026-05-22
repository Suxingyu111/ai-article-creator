import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import EditorView from './EditorView.vue'
import { downloadArticleAssetPackage, getArticle, listArticleAssets, reviseAsset } from '../api/articles'

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { articleId: 'article_123' } }),
}))

vi.mock('../api/articles', () => ({
  downloadArticleAssetPackage: vi.fn(),
  getArticle: vi.fn(),
  listArticleAssets: vi.fn(),
  reviseAsset: vi.fn(),
}))

vi.mock('../components/ArticleEditorPane.vue', () => ({
  default: {
    props: ['markdown'],
    template: '<article class="rendered-article"><h1>测试标题</h1><p>测试正文</p></article>',
  },
}))

vi.mock('../components/AssetStrategyPanel.vue', () => ({
  default: {
    props: ['assets'],
    emits: ['revise'],
    template: `
      <aside class="asset-panel-stub">
        <button type="button" @click="$emit('revise', { assetId: 'asset_123', action: 'replace_search' })">换一张</button>
        <button type="button" @click="$emit('revise', { assetId: 'asset_123', action: 'regenerate' })">重新生成</button>
        <button type="button" @click="$emit('revise', { assetId: 'asset_123', action: 'detach' })">移除</button>
      </aside>
    `,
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
    vi.mocked(reviseAsset).mockReset()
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

  it.each([
    ['换一张', 'replace_search', '换成更贴合正文语义的新图片'],
    ['重新生成', 'regenerate', '基于当前配图意图重新生成'],
    ['移除', 'detach', '从文章中移除该素材'],
  ] as const)(
    'submits %s asset revision and reloads article state',
    async (buttonText, action, instruction) => {
      vi.mocked(reviseAsset).mockResolvedValue({
        asset_revision_id: 'assetrev_123',
        asset_id: action === 'detach' ? null : 'asset_456',
        status: 'applied',
        preview_url: action === 'detach' ? null : '/generated-assets/run_1/asset_new.svg',
        caption: instruction,
        metadata: {},
      })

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

      await findButton(wrapper, buttonText).trigger('click')
      await flushPromises()

      expect(reviseAsset).toHaveBeenCalledWith('asset_123', {
        article_id: 'article_123',
        version_id: 'version_1',
        action,
        instruction,
        provider_preference: ['svg'],
      })
      expect(getArticle).toHaveBeenCalledTimes(2)
      expect(listArticleAssets).toHaveBeenCalledTimes(2)
    },
  )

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
