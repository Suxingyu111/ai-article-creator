<script setup lang="ts">
import { Download, DocumentCopy, FolderOpened } from '@element-plus/icons-vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import AppShell from '../layouts/AppShell.vue'
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Final Editor</p>
        <h2>文章编辑</h2>
      </div>
      <div class="page-actions">
        <el-button :icon="DocumentCopy">复制富文本</el-button>
        <el-button :icon="Download">导出 Markdown</el-button>
        <el-button type="primary" :icon="FolderOpened">素材包</el-button>
      </div>
    </div>

    <div class="workspace-grid editor-grid">
      <ArticleEditorPane />
      <AssetStrategyPanel />
    </div>
  </AppShell>
</template>
