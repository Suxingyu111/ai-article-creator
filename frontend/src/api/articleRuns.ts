export { ApiError } from './http'

import { apiUrl, requestJson } from './http'
import type {
  ArticleRunCreateRequest,
  ArticleRunCreatedResponse,
  ArticleRunDetail,
  ArticleRunStatusResponse,
  ResumeOutlineRequest,
  ResumeTitleRequest,
} from '../types/articleRuns'

export function createArticleRun(payload: ArticleRunCreateRequest) {
  return requestJson<ArticleRunCreatedResponse>('/api/articles/runs', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getArticleRun(runId: string) {
  return requestJson<ArticleRunDetail>(`/api/articles/runs/${runId}`)
}

export function cancelArticleRun(runId: string) {
  return requestJson<ArticleRunStatusResponse>(`/api/articles/runs/${runId}/cancel`, {
    method: 'POST',
  })
}

export function resumeArticleTitle(runId: string, payload: ResumeTitleRequest) {
  return requestJson<ArticleRunStatusResponse>(`/api/articles/runs/${runId}/resume-title`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function resumeArticleOutline(runId: string, payload: ResumeOutlineRequest) {
  return requestJson<ArticleRunStatusResponse>(`/api/articles/runs/${runId}/resume-outline`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function articleRunEventsUrl(runId: string) {
  return apiUrl(`/api/articles/runs/${runId}/events?follow=true`)
}
