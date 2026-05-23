import { defineStore } from 'pinia'

import {
  articleRunEventsUrl,
  cancelArticleRun,
  createArticleRun,
  getArticleRun,
  resumeArticleOutline,
  resumeArticleAssetPlan,
  resumeArticleTitle,
  reviseArticleAssetPlan,
} from '../api/articleRuns'
import type {
  ArticleRunCreateRequest,
  ArticleRunDetail,
  ArticleRunEvent,
  ArticleRunStatusResponse,
  ResumeOutlineRequest,
  ResumeAssetPlanRequest,
  ResumeTitleRequest,
  ResolvedArticleStyle,
  TitleCandidate,
  VisualAssetPlanSlot,
} from '../types/articleRuns'

interface ArticleRunState {
  currentRun: ArticleRunDetail | null
  recentRuns: ArticleRunDetail[]
  events: ArticleRunEvent[]
  isCreating: boolean
  isLoading: boolean
  error: string | null
  eventSource: EventSource | null
  streamingMarkdown: string
  titleCandidates: TitleCandidate[]
  generatedOutline: ResumeOutlineRequest['outline']
  generatedAssets: Array<Record<string, unknown>>
  assetPlanSlots: VisualAssetPlanSlot[]
  editorialQualityEvents: ArticleRunEvent[]
  resolvedArticleStyle: ResolvedArticleStyle | null
}

export const useArticleRunsStore = defineStore('articleRuns', {
  state: (): ArticleRunState => ({
    currentRun: null,
    recentRuns: [],
    events: [],
    isCreating: false,
    isLoading: false,
    error: null,
    eventSource: null,
    streamingMarkdown: '',
    titleCandidates: [],
    generatedOutline: [],
    generatedAssets: [],
    assetPlanSlots: [],
    editorialQualityEvents: [],
    resolvedArticleStyle: null,
  }),

  actions: {
    async create(payload: ArticleRunCreateRequest) {
      this.isCreating = true
      this.error = null

      try {
        const created = await createArticleRun(payload)
        return created
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      } finally {
        this.isCreating = false
      }
    },

    async load(runId: string) {
      this.isLoading = true
      this.error = null

      try {
        const run = await getArticleRun(runId)
        this.currentRun = run
        upsertRun(this.recentRuns, run)
        return run
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      } finally {
        this.isLoading = false
      }
    },

    async cancel(runId: string) {
      const result = await cancelArticleRun(runId)
      this.patchStatus(result)
      return result
    },

    async resumeTitle(runId: string, payload: ResumeTitleRequest) {
      try {
        const result = await resumeArticleTitle(runId, payload)
        this.patchStatus(result)
        if (this.currentRun?.run_id === runId) {
          this.currentRun = {
            ...this.currentRun,
            selected_title: payload.selected_title,
            title: payload.selected_title,
          }
        }
        return result
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      }
    },

    async resumeOutline(runId: string, payload: ResumeOutlineRequest) {
      try {
        const result = await resumeArticleOutline(runId, payload)
        this.patchStatus(result)
        if (this.currentRun?.run_id === runId) {
          this.currentRun = {
            ...this.currentRun,
            approved_outline: payload.outline,
          }
        }
        return result
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      }
    },

    async resumeAssetPlan(runId: string, payload: ResumeAssetPlanRequest) {
      try {
        const result = await resumeArticleAssetPlan(runId, payload)
        this.patchStatus(result)
        return result
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      }
    },

    async reviseAssetPlan(runId: string, instruction: string) {
      try {
        const result = await reviseArticleAssetPlan(runId, {
          instruction,
          max_slots: this.assetPlanSlots.length || null,
        })
        this.assetPlanSlots = normalizeAssetPlanSlots(result.asset_plan.slots)
        return result
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      }
    },

    connectEvents(runId: string) {
      this.disconnectEvents()
      this.events = []
      this.streamingMarkdown = ''
      this.titleCandidates = []
      this.generatedOutline = []
      this.generatedAssets = []
      this.assetPlanSlots = []
      this.editorialQualityEvents = []
      this.resolvedArticleStyle = null

      const source = new EventSource(articleRunEventsUrl(runId), { withCredentials: true })
      const handleMessage = (message: MessageEvent) => {
        try {
          const event = JSON.parse(message.data) as ArticleRunEvent
          if (this.events.some((item) => item.id === event.id)) {
            return
          }

          this.events = [...this.events, event].sort((left, right) => left.sequence - right.sequence)
          this.applyRunEvent(event)
          if (isTerminalEvent(event)) {
            this.disconnectEvents()
          }
        } catch {
          this.error = '事件流数据解析失败。'
        }
      }
      source.onerror = () => {
        if (this.currentRun && ['completed', 'failed', 'cancelled'].includes(this.currentRun.status)) {
          this.disconnectEvents()
          return
        }

        this.error = '事件流连接中断，稍后会自动重连。'
      }
      source.onmessage = handleMessage
      for (const eventName of [
        'run.created',
        'run.queued',
        'run.started',
        'run.status.changed',
        'run.cancelled',
        'hitl.resumed',
        'hitl.required',
        'hitl.waiting',
        'agent.started',
        'agent.completed',
        'title.candidates.created',
        'outline.created',
        'body.section.started',
        'body.delta',
        'body.section.completed',
        'body.completed',
        'asset.plan.created',
        'asset.plan.review_required',
        'asset.plan.updated',
        'asset.plan.resumed',
        'asset.slot.disabled',
        'asset.policy.loaded',
        'asset.slot.started',
        'asset.strategy.decided',
        'asset.provider.started',
        'asset.provider.failed',
        'asset.provider.fallback',
        'asset.candidates.created',
        'asset.candidate.rejected',
        'asset.candidates.scored',
        'asset.quality.checked',
        'asset.vision.checked',
        'asset.persistence.retried',
        'asset.storage.started',
        'asset.storage.completed',
        'asset.completed',
        'asset.placement.completed',
        'asset.slot.skipped',
        'asset.all_completed',
        'article.version.created',
        'editorial.style.resolved',
        'editorial.brief.created',
        'editorial.title.checked',
        'editorial.outline.checked',
        'editorial.body.section.checked',
        'editorial.claims.created',
        'editorial.claims.checked',
        'editorial.visual.plan.checked',
        'editorial.final.checked',
        'editorial.repair.started',
        'editorial.repair.completed',
        'editorial.review_required',
        'run.completed',
        'run.failed',
      ]) {
        source.addEventListener(eventName, handleMessage)
      }

      this.eventSource = source
    },

    replaceEventSnapshot(events: ArticleRunEvent[]) {
      this.disconnectEvents()
      this.events = normalizeEvents(events)
      this.streamingMarkdown = ''
      this.titleCandidates = []
      this.generatedOutline = []
      this.generatedAssets = []
      this.assetPlanSlots = []
      this.editorialQualityEvents = []
      this.resolvedArticleStyle = null

      for (const event of this.events) {
        this.applyRunEvent(event)
      }
    },

    resetRunTransient() {
      this.disconnectEvents()
      this.currentRun = null
      this.events = []
      this.streamingMarkdown = ''
      this.titleCandidates = []
      this.generatedOutline = []
      this.generatedAssets = []
      this.assetPlanSlots = []
      this.editorialQualityEvents = []
      this.resolvedArticleStyle = null
      this.error = null
    },

    disconnectEvents() {
      this.eventSource?.close()
      this.eventSource = null
    },

    patchStatus(result: ArticleRunStatusResponse) {
      if (this.currentRun?.run_id === result.run_id) {
        this.currentRun = {
          ...this.currentRun,
          status: result.status,
        }
      }
    },

    applyRunEvent(event: ArticleRunEvent) {
      if (isEditorialQualityEvent(event)) {
        this.editorialQualityEvents = upsertEvent(this.editorialQualityEvents, event)
      }
      if (event.event === 'editorial.style.resolved') {
        this.resolvedArticleStyle = normalizeResolvedArticleStyle(event)
      }
      if (event.event === 'run.status.changed') {
        const nextStatus = event.data.to_status
        if (typeof nextStatus === 'string' && this.currentRun) {
          this.currentRun = {
            ...this.currentRun,
            status: nextStatus as ArticleRunDetail['status'],
          }
        }
      }
      if (event.event === 'title.candidates.created') {
        const candidates = event.data.candidates
        if (Array.isArray(candidates)) {
          this.titleCandidates = candidates as TitleCandidate[]
        }
      }
      if (event.event === 'outline.created') {
        const outline = event.data.outline
        if (Array.isArray(outline)) {
          this.generatedOutline = outline as ResumeOutlineRequest['outline']
        }
      }
      if (event.event === 'hitl.resumed' && this.currentRun) {
        if (event.data.hitl === 'title' && typeof event.data.selected_title === 'string') {
          this.currentRun = {
            ...this.currentRun,
            selected_title: event.data.selected_title,
            title: event.data.selected_title,
          }
        }
        if (event.data.hitl === 'outline') {
          this.currentRun = {
            ...this.currentRun,
            approved_outline: this.generatedOutline,
          }
        }
      }
      if (event.event === 'body.delta' && typeof event.data.delta === 'string') {
        this.streamingMarkdown += event.data.delta
      }
      if (event.event === 'asset.completed') {
        this.generatedAssets = [...this.generatedAssets, event.data]
      }
      if (event.event === 'asset.plan.created') {
        const slots = event.data.slots
        if (Array.isArray(slots)) {
          this.assetPlanSlots = normalizeAssetPlanSlots(slots as VisualAssetPlanSlot[])
        }
      }
      if (event.event === 'asset.plan.review_required') {
        const slots = event.data.slots
        if (Array.isArray(slots)) {
          this.assetPlanSlots = normalizeAssetPlanSlots(slots as VisualAssetPlanSlot[])
        }
      }
      if (event.event === 'run.completed' && this.currentRun) {
        this.currentRun = {
          ...this.currentRun,
          status: 'completed',
        }
      }
      if (event.event === 'run.failed' && this.currentRun) {
        this.currentRun = {
          ...this.currentRun,
          status: 'failed',
          error_code: typeof event.data.error_code === 'string' ? event.data.error_code : null,
          error_message:
            typeof event.data.error_message === 'string' ? event.data.error_message : null,
        }
      }
    },
  },
})

function upsertRun(runs: ArticleRunDetail[], run: ArticleRunDetail) {
  const index = runs.findIndex((item) => item.run_id === run.run_id)
  if (index >= 0) {
    runs.splice(index, 1, run)
    return
  }

  runs.unshift(run)
}

function normalizeEvents(events: ArticleRunEvent[]) {
  const byId = new Map<string, ArticleRunEvent>()
  for (const event of events) {
    byId.set(event.id, event)
  }
  return [...byId.values()].sort((left, right) => left.sequence - right.sequence)
}

function normalizeAssetPlanSlots(slots: VisualAssetPlanSlot[]) {
  return slots.map((slot) => ({
    ...slot,
    enabled: slot.enabled ?? true,
  }))
}

function normalizeError(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return '请求失败，请稍后重试。'
}

function isTerminalEvent(event: ArticleRunEvent) {
  return ['run.completed', 'run.failed', 'run.cancelled'].includes(event.event)
}

function isEditorialQualityEvent(event: ArticleRunEvent) {
  return event.event.startsWith('editorial.') || event.event === 'asset.vision.checked'
}

function normalizeResolvedArticleStyle(event: ArticleRunEvent): ResolvedArticleStyle {
  return {
    id:
      typeof event.data.id === 'string'
        ? event.data.id
        : typeof event.data.article_style === 'string'
          ? event.data.article_style
          : 'default',
    label:
      typeof event.data.label === 'string'
        ? event.data.label
        : typeof event.data.style_label === 'string'
          ? event.data.style_label
          : '默认智能风格',
    version:
      typeof event.data.version === 'string'
        ? event.data.version
        : typeof event.data.style_version === 'string'
          ? event.data.style_version
          : 'style_v1',
    source:
      typeof event.data.source === 'string'
        ? event.data.source
        : typeof event.data.style_source === 'string'
          ? event.data.style_source
          : 'legacy_default',
  }
}

function upsertEvent(events: ArticleRunEvent[], event: ArticleRunEvent) {
  if (events.some((item) => item.id === event.id)) {
    return events
  }
  return [...events, event].sort((left, right) => left.sequence - right.sequence)
}
