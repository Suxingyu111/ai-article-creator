<script setup lang="ts">
import { EditPen, Plus, Refresh } from '@element-plus/icons-vue'
import AppShell from '../layouts/AppShell.vue'
import StatusPill from '../components/StatusPill.vue'

const articles = [
  {
    id: 'article_demo_1',
    title: 'AI 如何重塑个人知识管理',
    topic: '个人知识管理',
    status: 'draft' as const,
    updatedAt: '2026-05-18 22:14',
  },
  {
    id: 'article_demo_2',
    title: '内容创作者的配图自动化工作流',
    topic: 'AI 配图策略',
    status: 'published' as const,
    updatedAt: '2026-05-17 18:40',
  },
]
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Article Library</p>
        <h2>文章库</h2>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh">刷新</el-button>
        <RouterLink to="/articles/new">
          <el-button type="primary" :icon="Plus">新建创作</el-button>
        </RouterLink>
      </div>
    </div>

    <div class="metric-grid">
      <article class="metric-card">
        <span>本月文章</span>
        <strong>4</strong>
        <small>剩余额度 26</small>
      </article>
      <article class="metric-card">
        <span>平均耗时</span>
        <strong>12m</strong>
        <small>等待真实日志接入</small>
      </article>
      <article class="metric-card">
        <span>素材候选</span>
        <strong>38</strong>
        <small>Pexels / Mermaid / SVG</small>
      </article>
    </div>

    <el-table :data="articles" class="data-table">
      <el-table-column prop="title" label="标题" min-width="260" />
      <el-table-column prop="topic" label="选题" width="180" />
      <el-table-column label="状态" width="120">
        <template #default="{ row }">
          <StatusPill :status="row.status" />
        </template>
      </el-table-column>
      <el-table-column prop="updatedAt" label="更新时间" width="180" />
      <el-table-column label="操作" width="140" align="right">
        <template #default="{ row }">
          <RouterLink :to="`/editor/${row.id}`">
            <el-button size="small" :icon="EditPen">编辑</el-button>
          </RouterLink>
        </template>
      </el-table-column>
    </el-table>
  </AppShell>
</template>
