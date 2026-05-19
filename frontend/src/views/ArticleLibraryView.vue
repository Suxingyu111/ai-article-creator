<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { EditPen, Plus, Refresh } from '@element-plus/icons-vue'
import AppShell from '../layouts/AppShell.vue'
import StatusPill from '../components/StatusPill.vue'
import { listArticles } from '../api/articles'
import type { ArticleListItem, ArticleStatus } from '../types/articles'

const articles = ref<ArticleListItem[]>([])
const isLoading = ref(false)
const total = ref(0)
const filters = reactive<{ keyword: string; status: ArticleStatus | null }>({
  keyword: '',
  status: null,
})

const completedCount = computed(() => articles.value.filter((item) => item.status === 'completed').length)
const generatingCount = computed(() => articles.value.filter((item) => item.status === 'generating').length)
const assetCount = computed(() => articles.value.reduce((sum, item) => sum + item.asset_count, 0))

onMounted(() => {
  void loadArticles()
})

async function loadArticles() {
  isLoading.value = true
  try {
    const result = await listArticles({
      keyword: filters.keyword || null,
      status: filters.status,
    })
    articles.value = result.items
    total.value = result.total
  } finally {
    isLoading.value = false
  }
}

function formatTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Article Library</p>
        <h2>文章库</h2>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="isLoading" @click="loadArticles">刷新</el-button>
        <RouterLink to="/articles/new">
          <el-button type="primary" :icon="Plus">新建创作</el-button>
        </RouterLink>
      </div>
    </div>

    <div class="metric-grid">
      <article class="metric-card">
        <span>文章总数</span>
        <strong>{{ total }}</strong>
        <small>当前账号文章</small>
      </article>
      <article class="metric-card">
        <span>已完成</span>
        <strong>{{ completedCount }}</strong>
        <small>可进入编辑器</small>
      </article>
      <article class="metric-card">
        <span>生成中</span>
        <strong>{{ generatingCount }}</strong>
        <small>可回到工作台</small>
      </article>
      <article class="metric-card">
        <span>素材数量</span>
        <strong>{{ assetCount }}</strong>
        <small>当前页已落库素材</small>
      </article>
    </div>

    <section class="table-tools">
      <el-input v-model="filters.keyword" placeholder="搜索标题或选题" clearable @keyup.enter="loadArticles" />
      <el-select v-model="filters.status" clearable placeholder="状态">
        <el-option label="生成中" value="generating" />
        <el-option label="已完成" value="completed" />
        <el-option label="草稿" value="draft" />
        <el-option label="已归档" value="archived" />
      </el-select>
      <el-button type="primary" plain @click="loadArticles">筛选</el-button>
    </section>

    <el-table :data="articles" class="data-table" v-loading="isLoading">
      <el-table-column label="标题" min-width="210" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.title || row.topic }}
        </template>
      </el-table-column>
      <el-table-column prop="topic" label="选题" min-width="140" show-overflow-tooltip />
      <el-table-column label="状态" width="92">
        <template #default="{ row }">
          <StatusPill :status="row.status" />
        </template>
      </el-table-column>
      <el-table-column prop="asset_count" label="素材" width="80" />
      <el-table-column label="更新时间" width="154">
        <template #default="{ row }">
          {{ formatTime(row.updated_at) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="104" align="right">
        <template #default="{ row }">
          <RouterLink :to="row.status === 'generating' && row.latest_run_id ? `/workspace/${row.latest_run_id}` : `/editor/${row.id}`">
            <el-button size="small" :icon="EditPen">
              {{ row.status === 'generating' ? '进度' : '编辑' }}
            </el-button>
          </RouterLink>
        </template>
      </el-table-column>
    </el-table>
  </AppShell>
</template>
