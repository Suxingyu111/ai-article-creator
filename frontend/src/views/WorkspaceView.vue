<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Check, Close, Refresh } from '@element-plus/icons-vue'

import AgentTimeline from '../components/AgentTimeline.vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import QuotaPanel from '../components/QuotaPanel.vue'
import StatusPill from '../components/StatusPill.vue'
import AppShell from '../layouts/AppShell.vue'
import { useArticleRunsStore } from '../stores/articleRuns'
import type { ArticleRunDetail, OutlineItem } from '../types/articleRuns'

const route = useRoute()
const store = useArticleRunsStore()

const titleDraft = reactive({
  selected: 'AI 如何重塑个人知识管理：从信息收藏到智能行动',
  feedback: '强调行动价值。',
})

const outlineDraft = reactive<{ outline: OutlineItem[]; feedback: string }>({
  outline: [
    { title: '为什么传统知识管理正在失效', goal: '引出痛点', expected_words: 600 },
    { title: 'AI 介入后的三层变化', goal: '解释能力变化', expected_words: 900 },
    { title: '从工具堆叠到行动闭环', goal: '给出实践路径', expected_words: 900 },
  ],
  feedback: '保留实践章节。',
})

const demoRun = computed<ArticleRunDetail>(() => ({
  run_id: 'run_demo',
  article_id: 'article_demo',
  topic: 'AI 如何改变个人知识管理',
  title: null,
  status: 'waiting_title',
  input: {
    topic: 'AI 如何改变个人知识管理',
    expected_length: 3000,
    visual_preference: ['pexels', 'mermaid', 'iconify'],
  },
  selected_title: null,
  approved_outline: null,
  started_at: null,
  completed_at: null,
  created_at: '2026-05-18T22:00:00Z',
  updated_at: '2026-05-18T22:00:00Z',
  error_code: null,
  error_message: null,
}))

const run = computed(() => store.currentRun ?? demoRun.value)
const runId = computed(() => String(route.params.runId ?? ''))

onMounted(async () => {
  if (!runId.value) return

  try {
    await store.load(runId.value)
    store.connectEvents(runId.value)
  } catch {
    ElMessage.warning(store.error ?? '暂未读取到真实任务，已显示工作台样例。')
  }
})

onBeforeUnmount(() => {
  store.disconnectEvents()
})

async function confirmTitle() {
  if (!runId.value) {
    ElMessage.info('当前是样例工作台。')
    return
  }

  await store.resumeTitle(runId.value, {
    selected_title: titleDraft.selected,
    source_candidate_id: 'title_1',
    user_edited: true,
    feedback: titleDraft.feedback,
  })
  ElMessage.success('标题已确认。')
}

async function confirmOutline() {
  if (!runId.value) {
    ElMessage.info('当前是样例工作台。')
    return
  }

  await store.resumeOutline(runId.value, {
    outline: outlineDraft.outline,
    feedback: outlineDraft.feedback,
  })
  ElMessage.success('大纲已确认。')
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Creation Workspace</p>
        <h2>{{ run.topic }}</h2>
      </div>
      <div class="page-actions">
        <StatusPill :status="run.status" />
        <el-button :icon="Refresh" @click="runId && store.load(runId)">同步</el-button>
        <el-button :icon="Close" plain @click="runId && store.cancel(runId)">取消</el-button>
      </div>
    </div>

    <div class="workspace-grid">
      <aside class="left-rail">
        <AgentTimeline :events="store.events" />
      </aside>

      <section class="center-stack">
        <section class="panel decision-panel">
          <div class="section-heading">
            <span>标题确认</span>
            <el-tag type="warning" effect="plain">Human-in-the-loop</el-tag>
          </div>
          <el-radio-group v-model="titleDraft.selected" class="title-options">
            <el-radio value="AI 如何重塑个人知识管理：从信息收藏到智能行动">
              AI 如何重塑个人知识管理：从信息收藏到智能行动
            </el-radio>
            <el-radio value="停止囤积资料：用 AI 建立个人知识行动系统">
              停止囤积资料：用 AI 建立个人知识行动系统
            </el-radio>
          </el-radio-group>
          <el-input v-model="titleDraft.feedback" type="textarea" :rows="2" />
          <el-button type="primary" :icon="Check" @click="confirmTitle">确认标题</el-button>
        </section>

        <section class="panel decision-panel">
          <div class="section-heading">
            <span>大纲编辑</span>
            <el-tag type="warning" effect="plain">等待确认</el-tag>
          </div>
          <div class="outline-list">
            <div v-for="(item, index) in outlineDraft.outline" :key="index" class="outline-item">
              <el-input v-model="item.title" />
              <el-input v-model="item.goal" />
              <el-input-number v-model="item.expected_words" :min="50" :max="5000" />
            </div>
          </div>
          <el-input v-model="outlineDraft.feedback" type="textarea" :rows="2" />
          <el-button type="primary" :icon="Check" @click="confirmOutline">确认大纲</el-button>
        </section>

        <ArticleEditorPane />
      </section>

      <aside class="right-rail">
        <QuotaPanel />
        <AssetStrategyPanel />
      </aside>
    </div>
  </AppShell>
</template>
