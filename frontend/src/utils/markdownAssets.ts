export function replaceMarkdownAssetUrl(
  markdown: string,
  previousUrl: string | null | undefined,
  nextUrl: string | null | undefined,
) {
  if (!previousUrl || !nextUrl || previousUrl === nextUrl) {
    return markdown
  }

  return markdown.replace(previousUrl, nextUrl)
}

export function removeMarkdownAssetBlock(markdown: string, assetUrl: string | null | undefined) {
  if (!assetUrl) {
    return markdown
  }

  const lines = markdown.split(/\r?\n/)
  const nextLines: string[] = []

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    if (!isMarkdownImageLineForUrl(line, assetUrl)) {
      nextLines.push(line)
      continue
    }

    let cursor = index + 1
    while (cursor < lines.length && !lines[cursor]?.trim()) {
      cursor += 1
    }
    if (cursor < lines.length && isCaptionLine(lines[cursor] ?? '')) {
      cursor += 1
    }
    while (nextLines.length && !nextLines[nextLines.length - 1]?.trim()) {
      nextLines.pop()
    }
    index = cursor - 1
  }

  return nextLines.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

function isMarkdownImageLineForUrl(line: string, assetUrl: string) {
  const image = line.trim().match(/^!\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)$/)
  return image?.[1] === assetUrl
}

function isCaptionLine(line: string) {
  const trimmed = line.trim()
  return trimmed.startsWith('*') && trimmed.endsWith('*')
}
