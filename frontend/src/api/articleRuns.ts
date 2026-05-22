export { ApiError } from './http'

import { apiUrl, requestJson } from './http'
import type {
  ArticleRunCreateRequest,
  ArticleRunCreatedResponse,
  ArticleRunDetail,
  AgentExecutionLogResponse,
  ArticleRunStatusResponse,
  AssetPlanRevisionResponse,
  ResumeOutlineRequest,
  ResumeAssetPlanRequest,
  ResumeTitleRequest,
  ReviseAssetPlanRequest,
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

export function getArticleRunAgentLogs(runId: string) {
  return requestJson<AgentExecutionLogResponse>(`/api/articles/runs/${runId}/agent-logs`, {
    method: 'GET',
  })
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

export function resumeArticleAssetPlan(runId: string, payload: ResumeAssetPlanRequest) {
  return requestJson<ArticleRunStatusResponse>(`/api/articles/runs/${runId}/resume-asset-plan`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function reviseArticleAssetPlan(runId: string, payload: ReviseAssetPlanRequest) {
  return requestJson<AssetPlanRevisionResponse>(`/api/articles/runs/${runId}/asset-plan/revise`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function articleRunEventsUrl(runId: string) {
  return apiUrl(`/api/articles/runs/${runId}/events?follow=true`)
}
