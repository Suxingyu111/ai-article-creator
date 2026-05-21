<script setup lang="ts">
import type { ArticleRunStatus } from '../types/articleRuns'

const props = defineProps<{
  status: ArticleRunStatus | 'draft' | 'generating' | 'published' | 'archived' | 'idle'
}>()

const statusMap: Record<string, { label: string; type: 'primary' | 'success' | 'warning' | 'info' | 'danger' }> = {
  created: { label: '已创建', type: 'info' },
  running: { label: '运行中', type: 'primary' },
  waiting_title: { label: '待定标题', type: 'warning' },
  waiting_outline: { label: '待审大纲', type: 'warning' },
  waiting_asset_plan: { label: '待审配图', type: 'warning' },
  generating_body: { label: '正文生成', type: 'primary' },
  generating_assets: { label: '素材生成', type: 'primary' },
  completed: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  cancelled: { label: '已取消', type: 'info' },
  draft: { label: '草稿', type: 'info' },
  generating: { label: '生成中', type: 'primary' },
  archived: { label: '已归档', type: 'info' },
  published: { label: '可发布', type: 'success' },
  idle: { label: '待启动', type: 'info' },
}
</script>

<template>
  <el-tag :type="statusMap[props.status].type" effect="plain" round>
    {{ statusMap[props.status].label }}
  </el-tag>
</template>
