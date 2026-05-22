<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download, DocumentCopy, FolderOpened } from '@element-plus/icons-vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import { articleStyleLabel } from '../config/articleStyles'
import AppShell from '../layouts/AppShell.vue'
import { downloadArticleAssetPackage, getArticle, listArticleAssets, reviseAsset } from '../api/articles'
import type { ArticleAsset, ArticleDetail } from '../types/articles'

const route = useRoute()
const article = ref<ArticleDetail | null>(null)
const assets = ref<ArticleAsset[]>([])
const isLoading = ref(false)
const pendingAssetId = ref<string | null>(null)
const articleId = computed(() => String(route.params.articleId ?? ''))
const markdown = computed(() => article.value?.current_version?.content_markdown ?? '')
const editorialStyle = computed(() => {
  const value = article.value?.current_version?.content_json?.editorial_style
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const style = value as Record<string, unknown>
    return {
      label:
        typeof style.label === 'string'
          ? style.label
          : articleStyleLabel(typeof style.id === 'string' ? style.id : 'default'),
      version: typeof style.version === 'string' ? style.version : 'style_v1',
    }
  }
  return null
})
const exportBaseName = computed(() =>
  safeFilename(article.value?.title || article.value?.topic || 'article'),
)

onMounted(() => {
  if (articleId.value) {
    void loadArticle()
  }
})

async function loadArticle() {
  isLoading.value = true
  try {
    const [detail, assetList] = await Promise.all([
      getArticle(articleId.value),
      listArticleAssets(articleId.value),
    ])
    article.value = detail
    assets.value = assetList
  } finally {
    isLoading.value = false
  }
}

function handleAssistantApplied(payload: { versionId: string; contentMarkdown: string }) {
  if (!article.value?.current_version) return
  article.value = {
    ...article.value,
    current_version_id: payload.versionId,
    current_version: {
      ...article.value.current_version,
      id: payload.versionId,
      content_markdown: payload.contentMarkdown,
    },
  }
}

async function handleCopyRichText() {
  const contentMarkdown = markdown.value.trim()
  if (!contentMarkdown) {
    ElMessage.warning('暂无可复制正文。')
    return
  }

  try {
    const result = await copyRichArticleContent(contentMarkdown)
    if (result === 'selected') {
      ElMessage.warning('已选中正文内容，请按 Ctrl/Cmd+C 完成复制。')
    } else {
      ElMessage.success('已复制富文本。')
    }
  } catch {
    ElMessage.error('复制失败，请检查浏览器剪贴板权限。')
  }
}

function handleExportMarkdown() {
  const contentMarkdown = markdown.value.trim()
  if (!contentMarkdown) {
    ElMessage.warning('暂无可导出的 Markdown。')
    return
  }

  downloadTextFile(contentMarkdown, `${exportBaseName.value}.md`, 'text/markdown;charset=utf-8')
  ElMessage.success('Markdown 已导出。')
}

async function handleDownloadAssetPackage() {
  if (!article.value) {
    ElMessage.warning('暂无可导出的素材包。')
    return
  }
  if (assets.value.length === 0) {
    ElMessage.warning('暂无可下载素材。')
    return
  }

  try {
    const packageBlob = await downloadArticleAssetPackage(article.value.id)
    downloadBlobFile(packageBlob, `${exportBaseName.value}-素材包.zip`)
    ElMessage.success('素材包已打包下载。')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '素材包下载失败。')
  }
}

async function handleAssetRevision(payload: {
  assetId: string
  action: 'replace_search' | 'regenerate' | 'detach'
}) {
  if (!article.value) return
  if (pendingAssetId.value) return
  pendingAssetId.value = payload.assetId
  try {
    await reviseAsset(payload.assetId, {
      article_id: article.value.id,
      version_id: article.value.current_version_id,
      action: payload.action,
      instruction:
        payload.action === 'replace_search'
          ? '换成更贴合正文语义的新图片'
          : payload.action === 'regenerate'
            ? '基于当前配图意图重新生成'
            : '从文章中移除该素材',
      provider_preference: ['svg'],
    })
    await loadArticle()
    ElMessage.success(assetRevisionSuccessMessage(payload.action))
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '素材调整失败。')
  } finally {
    pendingAssetId.value = null
  }
}

function assetRevisionSuccessMessage(action: 'replace_search' | 'regenerate' | 'detach') {
  if (action === 'detach') {
    return '素材已从文章中移除。'
  }
  return action === 'regenerate' ? '素材已重新生成。' : '已换成新的配图。'
}

async function copyRichArticleContent(contentMarkdown: string) {
  const renderedArticle = document.querySelector<HTMLElement>('.rendered-article')
  const plainText =
    renderedArticle?.innerText?.trim() || renderedArticle?.textContent?.trim() || contentMarkdown
  const html = renderedArticle?.innerHTML
    ? `<article>${renderedArticle.innerHTML}</article>`
    : markdownToBasicHtml(contentMarkdown)
  const clipboard = navigator.clipboard as
    | (Clipboard & { write?: (items: ClipboardItem[]) => Promise<void> })
    | undefined

  try {
    if (clipboard?.write && typeof ClipboardItem !== 'undefined') {
      await clipboard.write([
        new ClipboardItem({
          'text/html': new Blob([html], { type: 'text/html' }),
          'text/plain': new Blob([plainText], { type: 'text/plain' }),
        }),
      ])
      return 'copied'
    }

    if (clipboard?.writeText) {
      await clipboard.writeText(plainText)
      return 'copied'
    }
  } catch {
    if (copyPlainTextWithTextarea(plainText)) {
      return 'copied'
    }
    if (selectRenderedArticleText(renderedArticle)) {
      return 'selected'
    }
    throw new Error('clipboard_write_failed')
  }

  if (!copyPlainTextWithTextarea(plainText)) {
    if (selectRenderedArticleText(renderedArticle)) {
      return 'selected'
    }
    throw new Error('clipboard_unavailable')
  }
  return 'copied'
}

function downloadTextFile(content: string, filename: string, type: string) {
  const blob = new Blob([content], { type })
  downloadBlobFile(blob, filename)
}

function downloadBlobFile(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function copyPlainTextWithTextarea(text: string) {
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', 'true')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  const copied = document.execCommand?.('copy') ?? false
  textarea.remove()
  return copied
}

function selectRenderedArticleText(renderedArticle: HTMLElement | null) {
  if (!renderedArticle) return false
  const selection = window.getSelection()
  if (!selection) return false
  const range = document.createRange()
  range.selectNodeContents(renderedArticle)
  selection.removeAllRanges()
  selection.addRange(range)
  return true
}

function markdownToBasicHtml(contentMarkdown: string) {
  return contentMarkdown
    .split(/\r?\n/)
    .map((line) => {
      const trimmed = line.trim()
      if (!trimmed) return ''
      if (trimmed.startsWith('# ')) return `<h1>${escapeHtml(trimmed.slice(2))}</h1>`
      if (trimmed.startsWith('## ')) return `<h2>${escapeHtml(trimmed.slice(3))}</h2>`
      if (trimmed.startsWith('### ')) return `<h3>${escapeHtml(trimmed.slice(4))}</h3>`
      const image = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)$/)
      if (image) {
        return `<figure><img src="${escapeHtml(image[2])}" alt="${escapeHtml(image[1])}"></figure>`
      }
      return `<p>${escapeHtml(trimmed)}</p>`
    })
    .filter(Boolean)
    .join('')
}

function escapeHtml(value: string) {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function safeFilename(value: string) {
  return value.trim().replace(/[\\/:*?"<>|]+/g, '-').slice(0, 80) || 'article'
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Final Editor</p>
        <h2>{{ article?.title || article?.topic || '文章编辑' }}</h2>
        <div v-if="editorialStyle" class="page-meta">
          <el-tag effect="plain">{{ editorialStyle.label }}</el-tag>
          <small>{{ editorialStyle.version }}</small>
        </div>
      </div>
      <div class="page-actions">
        <el-button :icon="DocumentCopy" data-test="copy-rich-text" @click="handleCopyRichText">
          复制富文本
        </el-button>
        <el-button :icon="Download" data-test="export-markdown" @click="handleExportMarkdown">
          导出 Markdown
        </el-button>
        <el-button
          type="primary"
          :icon="FolderOpened"
          data-test="download-asset-package"
          @click="handleDownloadAssetPackage"
        >
          素材包
        </el-button>
      </div>
    </div>

    <div class="workspace-grid editor-grid">
      <ArticleEditorPane
        v-loading="isLoading"
        :markdown="markdown"
        :article-id="article?.id"
        :version-id="article?.current_version_id"
        @applied="handleAssistantApplied"
      />
      <AssetStrategyPanel
        :assets="assets"
        :pending-asset-id="pendingAssetId"
        @revise="handleAssetRevision"
      />
    </div>
  </AppShell>
</template>
