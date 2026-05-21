import { describe, expect, it } from 'vitest'

import { removeMarkdownAssetBlock, replaceMarkdownAssetUrl } from './markdownAssets'

describe('markdown asset helpers', () => {
  it('replaces the inline image URL while keeping the surrounding markdown stable', () => {
    const markdown = [
      '正文段落。',
      '',
      '![旧图](/generated-assets/run_1/asset_old.svg)',
      '',
      '*旧图说明*',
    ].join('\n')

    expect(
      replaceMarkdownAssetUrl(
        markdown,
        '/generated-assets/run_1/asset_old.svg',
        '/generated-assets/run_1/asset_new.svg',
      ),
    ).toBe(
      [
        '正文段落。',
        '',
        '![旧图](/generated-assets/run_1/asset_new.svg)',
        '',
        '*旧图说明*',
      ].join('\n'),
    )
  })

  it('leaves markdown unchanged when the revision has no preview URL', () => {
    const markdown = '![旧图](/generated-assets/run_1/asset_old.svg)'

    expect(replaceMarkdownAssetUrl(markdown, '/generated-assets/run_1/asset_old.svg', null)).toBe(
      markdown,
    )
  })

  it('removes an inline image block and its caption for a detached asset', () => {
    const markdown = [
      '第一段正文。',
      '',
      '![旧图](/generated-assets/run_1/asset_old.svg)',
      '',
      '*旧图说明*',
      '',
      '第二段正文。',
    ].join('\n')

    expect(removeMarkdownAssetBlock(markdown, '/generated-assets/run_1/asset_old.svg')).toBe(
      ['第一段正文。', '', '第二段正文。'].join('\n'),
    )
  })
})
