<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Download, DocumentCopy, FolderOpened } from '@element-plus/icons-vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import AppShell from '../layouts/AppShell.vue'
import { getArticle } from '../api/articles'
import type { ArticleDetail } from '../types/articles'

const route = useRoute()
const article = ref<ArticleDetail | null>(null)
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
    article.value = await getArticle(articleId.value)
  } finally {
    isLoading.value = false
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
      <ArticleEditorPane v-loading="isLoading" :markdown="markdown" />
      <AssetStrategyPanel />
    </div>
  </AppShell>
</template>
