<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Check,
  Close,
  DocumentCopy,
  Download,
  FolderOpened,
  MagicStick,
  Refresh,
} from '@element-plus/icons-vue'

import AgentTimeline from '../components/AgentTimeline.vue'
import ArticleEditorPane from '../components/ArticleEditorPane.vue'
import AssetStrategyPanel from '../components/AssetStrategyPanel.vue'
import EditorialQualityPanel from '../components/EditorialQualityPanel.vue'
import StatusPill from '../components/StatusPill.vue'
import { articleStyleLabel, articleStyleOptions } from '../config/articleStyles'
import AppShell from '../layouts/AppShell.vue'
import { downloadArticleAssetPackage, getArticle, listArticleAssets } from '../api/articles'
import { useArticleRunsStore } from '../stores/articleRuns'
import { useAuthStore } from '../stores/auth'
import type { ArticleAsset, ArticleDetail } from '../types/articles'
import type {
  ArticleRunCreateRequest,
  ArticleRunDetail,
  ArticleRunEvent,
  OutlineItem,
  VisualStrategy,
} from '../types/articleRuns'
import type { VisualAssetPlanSlot } from '../types/articleRuns'

const route = useRoute()
const router = useRouter()
const store = useArticleRunsStore()
const auth = useAuthStore()

type WorkspaceMode = 'create' | 'run' | 'article'
type WorkspaceStep = 'title' | 'outline' | 'body' | 'asset_plan' | 'asset_generation'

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
const allVisualProviderValues = visualOptions.map((option) => option.value)

const creationForm = reactive<ArticleRunCreateRequest>({
  topic: topicFromQuery() || '',
  audience: '',
  tone: '',
  article_style: 'default',
  visual_preference: [...allVisualProviderValues],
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
const articleRouteId = computed(() => String(route.params.articleId ?? ''))
const activeRunId = computed(() => run.value?.run_id ?? runId.value)
const workspaceMode = computed<WorkspaceMode>(() => {
  if (route.name === 'workspace-run' && runId.value) return 'run'
  if (route.name === 'workspace-article' && articleRouteId.value) return 'article'
  return 'create'
})
const isCreationMode = computed(() => workspaceMode.value === 'create')
const titleOptions = computed(() => store.titleCandidates)
const outlineItems = computed(() => outlineDraft.outline)
const assetPlanSlots = computed(() => store.assetPlanSlots)
const article = ref<ArticleDetail | null>(null)
const articleAssets = ref<ArticleAsset[]>([])
const isArticleLoading = ref(false)
const canConfirmTitle = computed(
  () => run.value?.status === 'waiting_title' && Boolean(titleDraft.selected.trim()),
)
const canConfirmOutline = computed(
  () => run.value?.status === 'waiting_outline' && outlineDraft.outline.length > 0,
)
const canConfirmAssetPlan = computed(
  () => run.value?.status === 'waiting_asset_plan' && assetPlanSlots.value.length > 0,
)
const pageTitle = computed(() => article.value?.title || run.value?.topic || article.value?.topic || '创作任务')
const styleLabel = computed(
  () =>
    store.resolvedArticleStyle?.label ??
    articleVersionStyle.value?.label ??
    articleStyleLabel(run.value?.input.article_style ?? 'default'),
)
const styleVersion = computed(
  () =>
    store.resolvedArticleStyle?.version ??
    articleVersionStyle.value?.version ??
    String(run.value?.input.style_profile_snapshot?.version ?? 'style_v1'),
)
const isHitlRequired = computed(() => run.value?.input.hitl_mode === 'required')
const titleModeLabel = computed(() => (isHitlRequired.value ? 'Human-in-the-loop' : '自动确认'))
const outlineModeLabel = computed(() => {
  if (!isHitlRequired.value) return '自动确认'
  return run.value?.status === 'waiting_outline' ? '等待确认' : 'Human-in-the-loop'
})
const runStatus = computed(() => run.value?.status ?? null)
const titleStepCompleted = computed(
  () =>
    Boolean(run.value?.selected_title || run.value?.title) ||
    [
      'waiting_outline',
      'generating_body',
      'waiting_asset_plan',
      'generating_assets',
      'completed',
    ].includes(runStatus.value ?? ''),
)
const outlineStepCompleted = computed(
  () =>
    Boolean(run.value?.approved_outline?.length) ||
    ['generating_body', 'waiting_asset_plan', 'generating_assets', 'completed'].includes(
      runStatus.value ?? '',
    ),
)
const showTitleStep = computed(() => Boolean(run.value) && !titleStepCompleted.value)
const showOutlineStep = computed(
  () =>
    Boolean(run.value) &&
    titleStepCompleted.value &&
    !outlineStepCompleted.value &&
    (Boolean(outlineItems.value.length) ||
      ['running', 'waiting_outline'].includes(runStatus.value ?? '')),
)
const showBodyStep = computed(
  () =>
    outlineStepCompleted.value ||
    store.streamingMarkdown.length > 0 ||
    ['generating_body', 'waiting_asset_plan', 'generating_assets'].includes(runStatus.value ?? ''),
)
const currentWorkspaceStep = computed<WorkspaceStep | null>(() => {
  if (!run.value) return null
  if (run.value.status === 'created' || run.value.status === 'waiting_title') return 'title'
  if (run.value.status === 'waiting_outline') return 'outline'
  if (run.value.status === 'generating_body') return 'body'
  if (run.value.status === 'waiting_asset_plan') return 'asset_plan'
  if (run.value.status === 'generating_assets') return 'asset_generation'
  if (run.value.status === 'running') {
    if (outlineStepCompleted.value) return 'body'
    if (titleStepCompleted.value) return 'outline'
    return 'title'
  }
  return null
})
const titleStepStatusText = computed(() => {
  if (currentWorkspaceStep.value === 'title') {
    return titleOptions.value.length || runStatus.value === 'waiting_title'
      ? '等待你确认标题'
      : '正在生成标题候选'
  }
  return titleStepCompleted.value ? '标题已确认' : '即将开始'
})
const outlineStepStatusText = computed(() => {
  if (currentWorkspaceStep.value === 'outline') {
    return outlineItems.value.length || runStatus.value === 'waiting_outline'
      ? '等待你确认大纲'
      : '正在生成大纲'
  }
  return outlineStepCompleted.value ? '大纲已确认' : '标题确认后开始'
})
const bodyStepStatusText = computed(() => {
  if (currentWorkspaceStep.value === 'body') return '正在生成正文'
  if (showBodyStep.value) return '正文已生成'
  return '大纲确认后开始'
})
const assetPlanStepStatusText = computed(() => {
  if (currentWorkspaceStep.value === 'asset_plan') return '等待你确认配图方案'
  if (currentWorkspaceStep.value === 'asset_generation') return '正在生成配图素材'
  return '正文完成后开始'
})
const allowedProviders = computed(() => new Set(auth.membership?.allowed_providers ?? []))
const allowedProviderValues = computed<VisualStrategy[]>(() => {
  if (!auth.membership) return [...allVisualProviderValues]
  if (auth.membership.tier === 'vip' || auth.membership.tier === 'admin') {
    return allowedProviders.value.size > 0
      ? allVisualProviderValues.filter((provider) => allowedProviders.value.has(provider))
      : [...allVisualProviderValues]
  }
  return allVisualProviderValues.filter((provider) => allowedProviders.value.has(provider))
})
const allowedProviderSet = computed(() => new Set(allowedProviderValues.value))
const selectableVisualOptions = computed(() =>
  visualOptions.filter((option) => allowedProviderSet.value.has(option.value)),
)
const unavailableVisualOptions = computed(() =>
  visualOptions.filter((option) => !allowedProviderSet.value.has(option.value)),
)
const selectedVisualProviderCount = computed(
  () =>
    (creationForm.visual_preference ?? []).filter((provider) =>
      allowedProviderSet.value.has(provider),
    ).length,
)
const visualSelectAllLabel = computed(() =>
  auth.membership?.tier === 'free' ? '全选可用来源' : '全选全部来源',
)
const isCompletedEditorMode = computed(() => Boolean(article.value?.current_version))
const showCompletedWorkflowPanels = computed(() => workspaceMode.value === 'run')
const isArticlePendingMode = computed(
  () => workspaceMode.value === 'article' && Boolean(article.value) && !article.value?.current_version,
)
const completedMarkdown = computed(() => article.value?.current_version?.content_markdown ?? '')
const exportBaseName = computed(() =>
  safeFilename(article.value?.title || article.value?.topic || run.value?.topic || 'article'),
)
const articleVersionStyle = computed(() => {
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

const canCreateRun = computed(
  () => Boolean(creationForm.topic.trim()) && selectedVisualProviderCount.value > 0 && !store.isCreating,
)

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
  () => [workspaceMode.value, runId.value, articleRouteId.value] as const,
  async ([mode, nextRunId, nextArticleId]) => {
    if (mode === 'create') {
      store.resetRunTransient()
      article.value = null
      articleAssets.value = []
      const nextTopic = topicFromQuery()
      creationForm.topic = nextTopic || ''
      return
    }
    if (mode === 'article') {
      store.resetRunTransient()
      article.value = null
      articleAssets.value = []
      if (nextArticleId) {
        await loadArticle(nextArticleId)
      }
      return
    }
    article.value = null
    articleAssets.value = []
    if (nextRunId) {
      await loadRun(nextRunId)
    }
  },
  { immediate: true },
)

watch(
  () => [run.value?.status, run.value?.article_id] as const,
  async ([status, articleId]) => {
    if (status === 'completed' && articleId && article.value?.id !== articleId) {
      await loadArticle(articleId)
    }
  },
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
  creationForm.visual_preference = [...allowedProviderValues.value]
}

function sanitizeVisualPreferences() {
  const allowed = allowedProviderValues.value
  const allowedSet = new Set(allowed)
  const filtered = (creationForm.visual_preference ?? []).filter((provider) =>
    allowedSet.has(provider),
  )
  return filtered
}

function selectAllVisualProviders() {
  creationForm.visual_preference = [...allowedProviderValues.value]
}

async function loadRun(nextRunId: string) {
  try {
    const loaded = await store.load(nextRunId)
    if (loaded.status === 'completed') {
      await loadArticle(loaded.article_id, { loadLatestRun: false })
      return
    }
    store.connectEvents(nextRunId)
  } catch {
    ElMessage.warning(store.error ?? '暂未读取到真实任务。')
  }
}

async function loadArticle(articleId: string, options: { loadLatestRun?: boolean } = {}) {
  isArticleLoading.value = true
  try {
    const [detail, assets] = await Promise.all([getArticle(articleId), listArticleAssets(articleId)])
    article.value = detail
    articleAssets.value = assets
    let relatedRun = store.currentRun?.run_id === detail.latest_run_id ? store.currentRun : null
    if (
      options.loadLatestRun &&
      detail.latest_run_id &&
      store.currentRun?.run_id !== detail.latest_run_id
    ) {
      relatedRun = await loadRunContext(detail.latest_run_id)
    }
    if (detail.current_version && relatedRun?.status === 'completed') {
      applyCompletedArticleSummary(detail, assets)
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '最终文章加载失败，请稍后同步。')
  } finally {
    isArticleLoading.value = false
  }
}

function progressRouteForArticle() {
  return article.value?.latest_run_id
    ? { name: 'workspace-run', params: { runId: article.value.latest_run_id } }
    : { name: 'articles' }
}

async function loadRunContext(nextRunId: string) {
  try {
    const loaded = await store.load(nextRunId)
    if (loaded.status !== 'completed') {
      store.connectEvents(nextRunId)
    }
    return loaded
  } catch {
    ElMessage.warning(store.error ?? '暂未读取到创作过程。')
    return null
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
      visual_preference: sanitizeVisualPreferences(),
    })
    ElMessage.success('创作任务已创建，正在进入生成流程。')
    await router.replace(`/workspace/runs/${created.run_id}`)
  } catch {
    ElMessage.error(store.error ?? '创作任务创建失败。')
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
  const contentMarkdown = completedMarkdown.value.trim()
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
  const contentMarkdown = completedMarkdown.value.trim()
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
  if (articleAssets.value.length === 0) {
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

async function handleSync() {
  if (article.value?.id || articleRouteId.value) {
    await loadArticle(article.value?.id || articleRouteId.value)
  }
  if (activeRunId.value) {
    await loadRun(activeRunId.value)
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

function applyCompletedArticleSummary(detail: ArticleDetail, assets: ArticleAsset[]) {
  store.replaceEventSnapshot(buildCompletedArticleEvents(detail, assets))
}

function buildCompletedArticleEvents(detail: ArticleDetail, assets: ArticleAsset[]): ArticleRunEvent[] {
  const runId = detail.latest_run_id ?? run.value?.run_id ?? detail.id
  const createdAt = detail.updated_at ?? new Date().toISOString()
  const events: ArticleRunEvent[] = []
  let sequence = 1

  function push(event: string, data: Record<string, unknown>) {
    events.push({
      id: `summary_${runId}_${sequence}_${event}`,
      run_id: runId,
      event,
      sequence,
      created_at: createdAt,
      data,
    })
    sequence += 1
  }

  for (const agentName of [
    'title_agent',
    'outline_agent',
    'body_agent',
    'asset_analysis_agent',
    'asset_generation_agent',
  ]) {
    push('agent.completed', { agent_name: agentName })
  }

  const contentJson = recordValue(detail.current_version?.content_json)
  const style = recordValue(contentJson.editorial_style)
  if (Object.keys(style).length > 0) {
    push('editorial.style.resolved', style)
  }

  const quality = recordValue(contentJson.editorial_quality)
  const dimensionScores = recordValue(quality.dimension_scores)
  const metrics = recordValue(quality.metrics)
  const finalScore = numericValue(quality.score)
  const passed = typeof quality.passed === 'boolean' ? quality.passed : true
  const issueCodes = Array.isArray(quality.issue_codes) ? quality.issue_codes.map(String) : []
  const unresolvedHighRiskCount = numericValue(metrics.unresolved_high_risk_count) ?? 0

  push('editorial.brief.created', {
    reader_pain_points: [`对「${detail.topic}」感兴趣，但缺少和自己日常相关的切入点。`],
  })
  if (Object.keys(quality).length > 0) {
    pushQualityEvent('editorial.title.checked', 'title')
    pushQualityEvent('editorial.outline.checked', 'outline')
    pushQualityEvent('editorial.body.section.checked', 'body')
    push('editorial.claims.checked', {
      passed: unresolvedHighRiskCount === 0,
      score: numericValue(dimensionScores.facts) ?? (unresolvedHighRiskCount === 0 ? 100 : 45),
      high_risk_count: unresolvedHighRiskCount,
      unresolved_high_risk_count: unresolvedHighRiskCount,
    })
    pushQualityEvent('editorial.visual.plan.checked', 'visuals')
    push('asset.vision.checked', {
      passed: true,
      score: numericValue(dimensionScores.visuals) ?? 80,
      asset_count: assets.length,
    })
    push('editorial.final.checked', {
      ...quality,
      passed,
      score: finalScore ?? 0,
      issue_codes: issueCodes,
      dimension_scores: dimensionScores,
      metrics,
    })
  }
  push('run.completed', { article_id: detail.id })

  function pushQualityEvent(event: string, dimension: string) {
    const score = numericValue(dimensionScores[dimension])
    push(event, {
      passed: score === null ? passed : score >= 75,
      score: score ?? finalScore ?? 0,
      issue_codes: issueCodes,
    })
  }

  return events
}

function recordValue(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}
}

function numericValue(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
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
                <div class="visual-preference-toolbar">
                  <small>
                    已选 {{ selectedVisualProviderCount }} / {{ allowedProviderValues.length }} 个可用来源
                  </small>
                  <el-button
                    size="small"
                    data-test="visual-select-all"
                    @click="selectAllVisualProviders"
                  >
                    {{ visualSelectAllLabel }}
                  </el-button>
                </div>
                <el-checkbox-group
                  v-model="creationForm.visual_preference"
                  class="visual-provider-grid"
                >
                  <el-checkbox-button
                    v-for="option in selectableVisualOptions"
                    :key="option.value"
                    class="visual-provider-option"
                    data-test="visual-provider-option"
                    :value="option.value"
                  >
                    {{ option.label }}
                  </el-checkbox-button>
                  <el-checkbox-button
                    v-for="option in unavailableVisualOptions"
                    :key="option.value"
                    class="visual-provider-option is-disabled-provider"
                    data-test="visual-provider-option"
                    :value="option.value"
                    disabled
                  >
                    {{ option.label }} · VIP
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
                生成标题和大纲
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
          <el-button :icon="Refresh" @click="handleSync">同步</el-button>
          <template v-if="isCompletedEditorMode">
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
          </template>
          <el-button
            v-else-if="activeRunId"
            :icon="Close"
            plain
            @click="store.cancel(activeRunId)"
          >
            取消
          </el-button>
        </div>
      </div>

      <div
        v-if="isCompletedEditorMode"
        class="workspace-grid"
        :class="showCompletedWorkflowPanels ? 'editor-workspace-grid' : 'editor-grid'"
      >
        <aside v-if="showCompletedWorkflowPanels" class="left-rail">
          <AgentTimeline :events="store.events" />
        </aside>

        <section class="center-stack">
          <ArticleEditorPane
            v-loading="isArticleLoading"
            :markdown="completedMarkdown"
            :article-id="article?.id"
            :version-id="article?.current_version_id"
            @applied="handleAssistantApplied"
          />
        </section>

        <aside v-if="showCompletedWorkflowPanels" class="right-rail">
          <EditorialQualityPanel :events="store.editorialQualityEvents" />
          <AssetStrategyPanel :assets="articleAssets" />
        </aside>
      </div>

      <div v-else-if="isArticlePendingMode" class="workspace-grid editor-grid">
        <section class="center-stack">
          <section class="panel pending-article-panel">
            <div class="section-heading">
              <span>文章仍在创作流程中</span>
              <el-tag effect="plain">{{ article?.status }}</el-tag>
            </div>
            <p>
              当前文章还没有可编辑的最终版本。可以回到生成进度页继续选择标题、大纲，或查看正文和配图生成过程。
            </p>
            <RouterLink :to="progressRouteForArticle()">
              <el-button type="primary">查看生成进度</el-button>
            </RouterLink>
          </section>
        </section>
      </div>

    <div v-else class="workspace-grid">
      <aside class="left-rail">
        <AgentTimeline :events="store.events" />
      </aside>

      <section class="center-stack">
        <section
          v-if="showTitleStep"
          class="panel decision-panel workflow-step-panel"
          :class="{
            'is-current-step': currentWorkspaceStep === 'title',
            'is-completed-step': titleStepCompleted,
          }"
          data-test="title-step-panel"
        >
          <div class="section-heading">
            <span>标题确认</span>
            <span class="step-heading-actions">
              <span
                class="step-status-badge"
                :class="{ 'is-active': currentWorkspaceStep === 'title' }"
              >
                <span class="step-status-dot" />
                {{ titleStepStatusText }}
              </span>
              <el-tag :type="isHitlRequired ? 'warning' : 'success'" effect="plain">{{ titleModeLabel }}</el-tag>
            </span>
          </div>
          <p v-if="currentWorkspaceStep === 'title'" class="step-running-hint">
            {{ titleStepStatusText }}
          </p>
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

        <section
          v-if="showOutlineStep"
          class="panel decision-panel workflow-step-panel"
          :class="{
            'is-current-step': currentWorkspaceStep === 'outline',
            'is-completed-step': outlineStepCompleted,
          }"
          data-test="outline-step-panel"
        >
          <div class="section-heading">
            <span>大纲编辑</span>
            <span class="step-heading-actions">
              <span
                class="step-status-badge"
                :class="{ 'is-active': currentWorkspaceStep === 'outline' }"
              >
                <span class="step-status-dot" />
                {{ outlineStepStatusText }}
              </span>
              <el-tag :type="isHitlRequired ? 'warning' : 'success'" effect="plain">{{ outlineModeLabel }}</el-tag>
            </span>
          </div>
          <p v-if="currentWorkspaceStep === 'outline'" class="step-running-hint">
            {{ outlineStepStatusText }}
          </p>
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

        <section
          v-if="showBodyStep"
          class="panel live-stream-panel workflow-step-panel"
          :class="{
            'is-current-step': currentWorkspaceStep === 'body',
            'is-completed-step': currentWorkspaceStep === 'asset_plan' || currentWorkspaceStep === 'asset_generation',
          }"
          data-test="body-step-panel"
        >
          <div class="section-heading">
            <span>正文流式生成</span>
            <span class="step-heading-actions">
              <span
                class="step-status-badge"
                :class="{ 'is-active': currentWorkspaceStep === 'body' }"
              >
                <span class="step-status-dot" />
                {{ bodyStepStatusText }}
              </span>
              <el-tag effect="plain">{{ store.streamingMarkdown.length }} 字符</el-tag>
            </span>
          </div>
          <p v-if="currentWorkspaceStep === 'body'" class="step-running-hint">
            {{ bodyStepStatusText }}
          </p>
          <ArticleEditorPane :markdown="store.streamingMarkdown" />
        </section>

        <section
          v-if="run?.status === 'waiting_asset_plan'"
          class="panel asset-review-panel workflow-step-panel"
          :class="{ 'is-current-step': currentWorkspaceStep === 'asset_plan' }"
        >
          <div class="section-heading">
            <span>配图方案审阅</span>
            <span class="step-heading-actions">
              <span
                class="step-status-badge"
                :class="{ 'is-active': currentWorkspaceStep === 'asset_plan' }"
              >
                <span class="step-status-dot" />
                {{ assetPlanStepStatusText }}
              </span>
              <el-tag type="warning" effect="plain">{{ assetPlanSlots.length }} 个槽位</el-tag>
            </span>
          </div>
          <p v-if="currentWorkspaceStep === 'asset_plan'" class="step-running-hint">
            {{ assetPlanStepStatusText }}
          </p>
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
