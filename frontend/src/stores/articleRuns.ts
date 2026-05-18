import { defineStore } from 'pinia'

import {
  articleRunEventsUrl,
  cancelArticleRun,
  createArticleRun,
  getArticleRun,
  resumeArticleOutline,
  resumeArticleTitle,
} from '../api/articleRuns'
import type {
  ArticleRunCreateRequest,
  ArticleRunDetail,
  ArticleRunEvent,
  ArticleRunStatusResponse,
  ResumeOutlineRequest,
  ResumeTitleRequest,
} from '../types/articleRuns'

interface ArticleRunState {
  currentRun: ArticleRunDetail | null
  recentRuns: ArticleRunDetail[]
  events: ArticleRunEvent[]
  isCreating: boolean
  isLoading: boolean
  error: string | null
  eventSource: EventSource | null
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
  }),

  actions: {
    async create(payload: ArticleRunCreateRequest) {
      this.isCreating = true
      this.error = null

      try {
        const created = await createArticleRun(payload)
        await this.load(created.run_id)
        this.connectEvents(created.run_id)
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
      const result = await resumeArticleTitle(runId, payload)
      this.patchStatus(result)
      return result
    },

    async resumeOutline(runId: string, payload: ResumeOutlineRequest) {
      const result = await resumeArticleOutline(runId, payload)
      this.patchStatus(result)
      return result
    },

    connectEvents(runId: string) {
      this.disconnectEvents()

      const source = new EventSource(articleRunEventsUrl(runId), { withCredentials: true })
      const handleMessage = (message: MessageEvent) => {
        try {
          const event = JSON.parse(message.data) as ArticleRunEvent
          this.events = [...this.events.filter((item) => item.id !== event.id), event].sort(
            (left, right) => left.sequence - right.sequence,
          )
        } catch {
          this.error = '事件流数据解析失败。'
        }
      }
      source.onerror = () => {
        this.error = '事件流连接中断，稍后会自动重连。'
      }
      source.onmessage = handleMessage
      for (const eventName of [
        'run.created',
        'run.cancelled',
        'hitl.resumed',
        'run.completed',
        'run.failed',
      ]) {
        source.addEventListener(eventName, handleMessage)
      }

      this.eventSource = source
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

function normalizeError(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }

  return '请求失败，请稍后重试。'
}
