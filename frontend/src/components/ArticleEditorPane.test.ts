import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ArticleEditorPane from './ArticleEditorPane.vue'

describe('ArticleEditorPane', () => {
  it('renders markdown images inline after the related paragraph', () => {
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
})
