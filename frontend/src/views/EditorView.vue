<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download, DocumentCopy, FolderOpened } from '@element-plus/icons-vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import AppShell from '../layouts/AppShell.vue'
import { getArticle, listArticleAssets, reviseAsset } from '../api/articles'
import type { ArticleAsset, ArticleDetail } from '../types/articles'

const route = useRoute()
const article = ref<ArticleDetail | null>(null)
const assets = ref<ArticleAsset[]>([])
const isLoading = ref(false)
const articleId = computed(() => String(route.params.articleId ?? ''))
const markdown = computed(() => article.value?.current_version?.content_markdown ?? '')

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

async function handleAssetRevision(payload: {
  assetId: string
  action: 'replace_search' | 'regenerate' | 'detach'
}) {
  if (!article.value) return
  try {
    const result = await reviseAsset(payload.assetId, {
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
    if (payload.action === 'detach') {
      assets.value = assets.value.filter((asset) => asset.id !== payload.assetId)
    } else if (result.asset_id) {
      assets.value = await listArticleAssets(article.value.id)
    }
    ElMessage.success('素材调整已生成。')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '素材调整失败。')
  }
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Final Editor</p>
        <h2>{{ article?.title || article?.topic || '文章编辑' }}</h2>
      </div>
      <div class="page-actions">
        <el-button :icon="DocumentCopy">复制富文本</el-button>
        <el-button :icon="Download">导出 Markdown</el-button>
        <el-button type="primary" :icon="FolderOpened">素材包</el-button>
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
      <AssetStrategyPanel :assets="assets" @revise="handleAssetRevision" />
    </div>
  </AppShell>
</template>
