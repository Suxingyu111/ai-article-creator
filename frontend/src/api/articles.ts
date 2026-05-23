import { requestBlob, requestJson } from './http'
import type {
  ArticleAsset,
  ArticleAssistantActionRequest,
  ArticleAssistantApplyRequest,
  ArticleAssistantSuggestion,
  ArticleDetail,
  ArticleListQuery,
  ArticleListResponse,
  ArticleStatusResponse,
  ArticleVersionCreateRequest,
  ArticleVersionCreatedResponse,
  AssetRevisionRequest,
  AssetRevisionResponse,
  ArticleVersion,
} from '../types/articles'

export function listArticles(query: ArticleListQuery = {}) {
  const params = new URLSearchParams()
  if (query.status) params.set('status', query.status)
  if (query.keyword) params.set('keyword', query.keyword)
  if (query.page) params.set('page', String(query.page))
  if (query.page_size) params.set('page_size', String(query.page_size))
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return requestJson<ArticleListResponse>(`/api/articles${suffix}`)
}

export function getArticle(articleId: string) {
  return requestJson<ArticleDetail>(`/api/articles/${articleId}`)
}

export function archiveArticle(articleId: string) {
  return requestJson<ArticleStatusResponse>(`/api/articles/${articleId}/archive`, {
    method: 'POST',
  })
}

export function listArticleVersions(articleId: string) {
  return requestJson<ArticleVersion[]>(`/api/articles/${articleId}/versions`)
}

export function createArticleVersion(articleId: string, payload: ArticleVersionCreateRequest) {
  return requestJson<ArticleVersionCreatedResponse>(`/api/articles/${articleId}/versions`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listArticleAssets(articleId: string) {
  return requestJson<ArticleAsset[]>(`/api/articles/${articleId}/assets`)
}

export function downloadArticleAssetPackage(articleId: string) {
  return requestBlob(`/api/articles/${articleId}/asset-package`)
}

export function createArticleAssistantAction(
  articleId: string,
  payload: ArticleAssistantActionRequest,
) {
  return requestJson<ArticleAssistantSuggestion>(`/api/articles/${articleId}/assistant-actions`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function applyArticleAssistantAction(
  articleId: string,
  suggestionId: string,
  payload: ArticleAssistantApplyRequest,
) {
  return requestJson<ArticleVersionCreatedResponse>(
    `/api/articles/${articleId}/assistant-actions/${suggestionId}/apply`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function rejectArticleAssistantAction(articleId: string, suggestionId: string) {
  return requestJson<ArticleAssistantSuggestion>(
    `/api/articles/${articleId}/assistant-actions/${suggestionId}/reject`,
    {
      method: 'POST',
    },
  )
}

export function reviseAsset(assetId: string, payload: AssetRevisionRequest) {
  return requestJson<AssetRevisionResponse>(`/api/assets/${assetId}/revise`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
