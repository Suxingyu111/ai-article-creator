<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Check, Close, EditPen, Refresh } from '@element-plus/icons-vue'

import AgentTimeline from '../components/AgentTimeline.vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import EditorialQualityPanel from '../components/EditorialQualityPanel.vue'
import QuotaPanel from '../components/QuotaPanel.vue'
import StatusPill from '../components/StatusPill.vue'
import { articleStyleLabel } from '../config/articleStyles'
import AppShell from '../layouts/AppShell.vue'
import { useArticleRunsStore } from '../stores/articleRuns'
import type { ArticleRunDetail, OutlineItem } from '../types/articleRuns'
import type { VisualAssetPlanSlot } from '../types/articleRuns'

const route = useRoute()
const store = useArticleRunsStore()

const titleDraft = reactive({
  selected: '',
  feedback: '',
})

const outlineDraft = reactive<{ outline: OutlineItem[]; feedback: string }>({
  outline: [],
  feedback: '',
})

const assetPlanDraft = reactive({
  feedback: '',
  reviseInstruction: '',
})

const run = computed<ArticleRunDetail | null>(() => store.currentRun)
const runId = computed(() => String(route.params.runId ?? ''))
const titleOptions = computed(() => store.titleCandidates)
const outlineItems = computed(() => outlineDraft.outline)
const assetPlanSlots = computed(() => store.assetPlanSlots)
const canConfirmTitle = computed(
  () => run.value?.status === 'waiting_title' && Boolean(titleDraft.selected.trim()),
)
const canConfirmOutline = computed(
  () => run.value?.status === 'waiting_outline' && outlineDraft.outline.length > 0,
)
const canConfirmAssetPlan = computed(
  () => run.value?.status === 'waiting_asset_plan' && assetPlanSlots.value.length > 0,
)
const pageTitle = computed(() => run.value?.topic ?? '创作任务')
const styleLabel = computed(
  () =>
    store.resolvedArticleStyle?.label ??
    articleStyleLabel(run.value?.input.article_style ?? 'default'),
)
const styleVersion = computed(
  () => store.resolvedArticleStyle?.version ?? String(run.value?.input.style_profile_snapshot?.version ?? 'style_v1'),
)
const isHitlRequired = computed(() => run.value?.input.hitl_mode === 'required')
const titleModeLabel = computed(() => (isHitlRequired.value ? 'Human-in-the-loop' : '自动确认'))
const outlineModeLabel = computed(() => {
  if (!isHitlRequired.value) return '自动确认'
  return run.value?.status === 'waiting_outline' ? '等待确认' : 'Human-in-the-loop'
})

watch(
  () => store.titleCandidates,
  (candidates) => {
    if (candidates[0]) {
      titleDraft.selected = candidates[0].title
    }
  },
)

watch(
  () => store.generatedOutline,
  (outline) => {
    outlineDraft.outline = outline.map((item) => ({ ...item }))
  },
  { deep: true },
)

onMounted(async () => {
  if (!runId.value) return

  try {
    await store.load(runId.value)
    store.connectEvents(runId.value)
  } catch {
    ElMessage.warning(store.error ?? '暂未读取到真实任务。')
  }
})

onBeforeUnmount(() => {
  store.disconnectEvents()
})

async function confirmTitle() {
  if (!runId.value || !canConfirmTitle.value) {
    return
  }

  const selectedCandidate = titleOptions.value.find((option) => option.title === titleDraft.selected)
  try {
    await store.resumeTitle(runId.value, {
      selected_title: titleDraft.selected,
      source_candidate_id: selectedCandidate?.id ?? null,
      user_edited: selectedCandidate?.title !== titleDraft.selected,
      feedback: titleDraft.feedback || null,
    })
    ElMessage.success('标题已确认，正在生成大纲。')
  } catch {
    ElMessage.error(store.error ?? '标题确认失败。')
  }
}

async function confirmOutline() {
  if (!runId.value || !canConfirmOutline.value) {
    return
  }

  try {
    await store.resumeOutline(runId.value, {
      outline: outlineItems.value.map((item) => ({ ...item })),
      feedback: outlineDraft.feedback || null,
    })
    ElMessage.success('大纲已确认，正在流式生成正文。')
  } catch {
    ElMessage.error(store.error ?? '大纲确认失败。')
  }
}

function updateSlotProviders(slot: VisualAssetPlanSlot, value: string | number) {
  const providers = String(value)
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean) as VisualAssetPlanSlot['provider_preference']
  slot.provider_preference = providers.length ? providers : ['svg']
}

function updateSlotQueries(slot: VisualAssetPlanSlot, value: string | number) {
  const queries = String(value)
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
  slot.search_queries = queries.length ? queries : [slot.visual_intent]
}

async function confirmAssetPlan() {
  if (!runId.value || !canConfirmAssetPlan.value) return
  try {
    await store.resumeAssetPlan(runId.value, {
      decision: 'approve',
      slots: assetPlanSlots.value,
      feedback: assetPlanDraft.feedback || null,
    })
    ElMessage.success('配图方案已确认，正在生成素材。')
  } catch {
    ElMessage.error(store.error ?? '配图方案确认失败。')
  }
}

async function skipAssetPlan() {
  if (!runId.value) return
  try {
    await store.resumeAssetPlan(runId.value, {
      decision: 'skip',
      slots: [],
      feedback: '用户跳过配图。',
    })
    ElMessage.success('已跳过配图，正在保存文章。')
  } catch {
    ElMessage.error(store.error ?? '跳过配图失败。')
  }
}

async function reviseAssetPlan() {
  if (!runId.value || !assetPlanDraft.reviseInstruction.trim()) return
  try {
    const result = await store.reviseAssetPlan(runId.value, assetPlanDraft.reviseInstruction)
    ElMessage.success(result.change_summary)
  } catch {
    ElMessage.error(store.error ?? 'AI 重拟配图方案失败。')
  }
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Creation Workspace</p>
        <h2>{{ pageTitle }}</h2>
        <div class="page-meta">
          <el-tag effect="plain">{{ styleLabel }}</el-tag>
          <small>{{ styleVersion }}</small>
        </div>
      </div>
      <div class="page-actions">
        <StatusPill v-if="run" :status="run.status" />
        <el-button :icon="Refresh" @click="runId && store.load(runId)">同步</el-button>
        <el-button :icon="Close" plain @click="runId && store.cancel(runId)">取消</el-button>
        <RouterLink v-if="run?.status === 'completed'" :to="`/editor/${run.article_id}`">
          <el-button type="primary" :icon="EditPen">进入编辑器</el-button>
        </RouterLink>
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
            <el-tag :type="isHitlRequired ? 'warning' : 'success'" effect="plain">{{ titleModeLabel }}</el-tag>
          </div>
          <el-radio-group v-if="titleOptions.length" v-model="titleDraft.selected" class="title-options">
            <el-radio v-for="option in titleOptions" :key="option.id" :value="option.title">
              {{ option.title }}
              <small>{{ option.style }} / {{ option.reason }}</small>
            </el-radio>
          </el-radio-group>
          <el-empty v-else description="等待 AI 生成标题候选" :image-size="72" />
          <el-input v-if="isHitlRequired" v-model="titleDraft.feedback" type="textarea" :rows="2" placeholder="可选：告诉 AI 大纲生成时需要注意什么" />
          <el-button v-if="isHitlRequired" type="primary" :icon="Check" :disabled="!canConfirmTitle" @click="confirmTitle">
            确认标题
          </el-button>
        </section>

        <section class="panel decision-panel">
          <div class="section-heading">
            <span>大纲编辑</span>
            <el-tag :type="isHitlRequired ? 'warning' : 'success'" effect="plain">{{ outlineModeLabel }}</el-tag>
          </div>
          <div v-if="outlineItems.length" class="outline-list">
            <div v-for="(item, index) in outlineItems" :key="index" class="outline-item">
              <el-input v-model="item.title" />
              <el-input v-model="item.goal" />
              <el-input-number v-model="item.expected_words" :min="50" :max="5000" />
            </div>
          </div>
          <el-empty v-else description="确认标题后，AI 会生成大纲" :image-size="72" />
          <el-input v-if="isHitlRequired" v-model="outlineDraft.feedback" type="textarea" :rows="2" placeholder="可选：确认前补充正文写作要求" />
          <el-button v-if="isHitlRequired" type="primary" :icon="Check" :disabled="!canConfirmOutline" @click="confirmOutline">
            确认大纲
          </el-button>
        </section>

        <section class="panel live-stream-panel">
          <div class="section-heading">
            <span>正文流式生成</span>
            <el-tag effect="plain">{{ store.streamingMarkdown.length }} 字符</el-tag>
          </div>
          <ArticleEditorPane :markdown="store.streamingMarkdown" />
        </section>

        <section v-if="run?.status === 'waiting_asset_plan'" class="panel asset-review-panel">
          <div class="section-heading">
            <span>配图方案审阅</span>
            <el-tag type="warning" effect="plain">{{ assetPlanSlots.length }} 个槽位</el-tag>
          </div>
          <div class="asset-review-toolbar">
            <el-input
              v-model="assetPlanDraft.reviseInstruction"
              placeholder="要求 AI 重拟，例如：减少表情包，多用真实图片和流程图"
            />
            <el-button plain @click="reviseAssetPlan">AI 重拟方案</el-button>
          </div>
          <div class="asset-plan-list">
            <article v-for="slot in assetPlanSlots" :key="slot.slot_id" class="asset-plan-item">
              <div class="asset-plan-item__header">
                <el-checkbox v-model="slot.enabled">启用</el-checkbox>
                <el-tag effect="plain">{{ slot.visual_type }}</el-tag>
                <small>{{ slot.section_id }} / {{ slot.target_block_id }}</small>
              </div>
              <el-input v-model="slot.visual_intent" placeholder="配图意图" />
              <el-input
                :model-value="slot.provider_preference.join(',')"
                placeholder="provider 顺序，逗号分隔"
                @update:model-value="(value: string | number) => updateSlotProviders(slot, value)"
              />
              <el-input
                :model-value="slot.search_queries.join(',')"
                placeholder="搜索词，逗号分隔"
                @update:model-value="(value: string | number) => updateSlotQueries(slot, value)"
              />
              <el-input v-model="slot.generation_prompt" type="textarea" :rows="2" />
              <div class="asset-plan-grid">
                <el-input v-model="slot.alt_text" placeholder="alt" />
                <el-input v-model="slot.caption" placeholder="caption" />
                <el-input v-model="slot.aspect_ratio" placeholder="比例" />
              </div>
              <p>{{ slot.paragraph_excerpt }}</p>
            </article>
          </div>
          <el-input
            v-model="assetPlanDraft.feedback"
            type="textarea"
            :rows="2"
            placeholder="可选：确认配图方案时附带反馈"
          />
          <div class="asset-review-actions">
            <el-button plain @click="skipAssetPlan">跳过配图</el-button>
            <el-button type="primary" :icon="Check" :disabled="!canConfirmAssetPlan" @click="confirmAssetPlan">
              确认配图方案
            </el-button>
          </div>
        </section>
      </section>

      <aside class="right-rail">
        <QuotaPanel />
        <EditorialQualityPanel :events="store.editorialQualityEvents" />
        <AssetStrategyPanel :assets="store.generatedAssets" />
      </aside>
    </div>
  </AppShell>
</template>
