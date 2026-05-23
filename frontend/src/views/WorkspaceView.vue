<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Check, Close, EditPen, MagicStick, Refresh } from '@element-plus/icons-vue'

import AgentTimeline from '../components/AgentTimeline.vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import EditorialQualityPanel from '../components/EditorialQualityPanel.vue'
import StatusPill from '../components/StatusPill.vue'
import { articleStyleLabel, articleStyleOptions } from '../config/articleStyles'
import AppShell from '../layouts/AppShell.vue'
import { useArticleRunsStore } from '../stores/articleRuns'
import { useAuthStore } from '../stores/auth'
import type {
  ArticleRunCreateRequest,
  ArticleRunDetail,
  OutlineItem,
  VisualStrategy,
} from '../types/articleRuns'
import type { VisualAssetPlanSlot } from '../types/articleRuns'

const route = useRoute()
const router = useRouter()
const store = useArticleRunsStore()
const auth = useAuthStore()

const creationForm = reactive<ArticleRunCreateRequest>({
  topic: topicFromQuery() || '',
  audience: '',
  tone: '',
  article_style: 'default',
  visual_preference: ['pexels', 'mermaid', 'iconify', 'svg'],
  hitl_mode: 'required',
  asset_plan_review: false,
})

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
const activeRunId = computed(() => run.value?.run_id ?? runId.value)
const isCreationMode = computed(() => !runId.value && !run.value)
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
const allowedProviders = computed(() => new Set(auth.membership?.allowed_providers ?? []))

const visualOptions: Array<{ label: string; value: VisualStrategy }> = [
  { label: 'Pexels 图库', value: 'pexels' },
  { label: 'Unsplash 图库', value: 'unsplash' },
  { label: 'Pixabay 图库', value: 'pixabay' },
  { label: 'Openverse 开放素材', value: 'openverse' },
  { label: 'Nano Banana 生图', value: 'nano_banana' },
  { label: 'OpenAI Images', value: 'openai_image' },
  { label: 'Mermaid 图表', value: 'mermaid' },
  { label: 'Iconify 图标', value: 'iconify' },
  { label: '本地表情包模板', value: 'local_meme_template' },
  { label: 'Imgflip 模板', value: 'imgflip' },
  { label: 'GIPHY 动图', value: 'giphy' },
  { label: '表情包搜索', value: 'bing_meme' },
  { label: 'SVG 概念图', value: 'svg' },
]

const resolvedVisualOptions = computed(() =>
  visualOptions.map((option) => ({
    ...option,
    disabled: allowedProviders.value.size > 0 && !allowedProviders.value.has(option.value),
  })),
)

const canCreateRun = computed(() => Boolean(creationForm.topic.trim()) && !store.isCreating)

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

watch(
  () => route.query.topic,
  () => {
    const nextTopic = topicFromQuery()
    if (nextTopic && isCreationMode.value) {
      creationForm.topic = nextTopic
    }
  },
)

watch(
  runId,
  async (nextRunId) => {
    if (!nextRunId) return
    await loadRun(nextRunId)
  },
  { immediate: true },
)

onMounted(async () => {
  try {
    await auth.refreshMembership()
    applyAllowedProviders()
  } catch {
    ElMessage.warning('会员权益暂未同步，已使用默认配图来源。')
  }
})

onBeforeUnmount(() => {
  store.disconnectEvents()
})

function topicFromQuery() {
  const value = route.query.topic
  return typeof value === 'string' ? value.trim() : ''
}

function applyAllowedProviders() {
  if (allowedProviders.value.size === 0) return
  const filtered = (creationForm.visual_preference ?? []).filter((provider) =>
    allowedProviders.value.has(provider),
  )
  creationForm.visual_preference = filtered.length ? filtered : ['svg']
}

async function loadRun(nextRunId: string) {
  try {
    await store.load(nextRunId)
    store.connectEvents(nextRunId)
  } catch {
    ElMessage.warning(store.error ?? '暂未读取到真实任务。')
  }
}

async function submitCreation() {
  if (!canCreateRun.value) return
  try {
    const created = await store.create({
      ...creationForm,
      topic: creationForm.topic.trim(),
      audience: creationForm.audience || null,
      tone: creationForm.tone || null,
    })
    ElMessage.success('创作任务已创建，正在进入生成流程。')
    await router.replace(`/workspace/${created.run_id}`)
  } catch {
    ElMessage.error(store.error ?? '创作任务创建失败。')
  }
}

async function confirmTitle() {
  if (!activeRunId.value || !canConfirmTitle.value) {
    return
  }

  const selectedCandidate = titleOptions.value.find((option) => option.title === titleDraft.selected)
  try {
    await store.resumeTitle(activeRunId.value, {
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
  if (!activeRunId.value || !canConfirmOutline.value) {
    return
  }

  try {
    await store.resumeOutline(activeRunId.value, {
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
  if (!activeRunId.value || !canConfirmAssetPlan.value) return
  try {
    await store.resumeAssetPlan(activeRunId.value, {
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
  if (!activeRunId.value) return
  try {
    await store.resumeAssetPlan(activeRunId.value, {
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
  if (!activeRunId.value || !assetPlanDraft.reviseInstruction.trim()) return
  try {
    const result = await store.reviseAssetPlan(activeRunId.value, assetPlanDraft.reviseInstruction)
    ElMessage.success(result.change_summary)
  } catch {
    ElMessage.error(store.error ?? 'AI 重拟配图方案失败。')
  }
}
</script>

<template>
  <AppShell>
    <template v-if="isCreationMode">
      <div class="workspace-start">
        <section class="workspace-start__intro">
          <h2>创作新文章</h2>
          <p>选题确认后，工作台会接续生成标题候选、大纲、正文和素材策略。</p>
        </section>

        <div class="workspace-grid creation-grid">
          <section class="panel form-panel creation-panel">
            <el-form label-position="top" @submit.prevent="submitCreation">
              <el-form-item>
                <el-input
                  v-model="creationForm.topic"
                  aria-label="选题"
                  class="topic-textarea"
                  data-test="workspace-topic-input"
                  maxlength="200"
                  resize="none"
                  show-word-limit
                  type="textarea"
                  :rows="3"
                  placeholder="请输入您想创作的文章选题，例如：2026年AI如何改变工作方式"
                />
              </el-form-item>
              <el-form-item label="文章风格">
                <el-radio-group v-model="creationForm.article_style" class="style-option-grid">
                  <el-radio
                    v-for="option in articleStyleOptions"
                    :key="option.value"
                    :value="option.value"
                    class="style-option"
                    border
                  >
                    <strong>{{ option.label }}</strong>
                  </el-radio>
                </el-radio-group>
              </el-form-item>
              <el-form-item label="配图偏好">
                <el-checkbox-group v-model="creationForm.visual_preference">
                  <el-checkbox-button
                    v-for="option in resolvedVisualOptions"
                    :key="option.value"
                    :value="option.value"
                    :disabled="option.disabled"
                  >
                    {{ option.label }}{{ option.disabled ? ' · VIP' : '' }}
                  </el-checkbox-button>
                </el-checkbox-group>
                <small v-if="auth.membership?.tier === 'free'" class="field-hint">
                  免费用户仅开放低成本图片来源，升级 VIP 可使用全部来源。
                </small>
              </el-form-item>
              <el-form-item label="配图方案">
                <el-switch
                  v-model="creationForm.asset_plan_review"
                  active-text="生成方案后人工审阅"
                  inactive-text="自动生成配图"
                />
              </el-form-item>
              <el-button
                type="primary"
                :icon="MagicStick"
                :loading="store.isCreating"
                :disabled="!canCreateRun"
                data-test="workspace-create-button"
                @click="submitCreation"
              >
                确定并开始生成
              </el-button>
            </el-form>
          </section>

        </div>
      </div>
    </template>

    <template v-else>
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
        <el-button :icon="Refresh" @click="activeRunId && store.load(activeRunId)">同步</el-button>
        <el-button :icon="Close" plain @click="activeRunId && store.cancel(activeRunId)">取消</el-button>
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
        <EditorialQualityPanel :events="store.editorialQualityEvents" />
        <AssetStrategyPanel :assets="store.generatedAssets" />
      </aside>
    </div>
    </template>
  </AppShell>
</template>
