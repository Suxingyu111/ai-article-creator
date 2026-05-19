import { requestJson } from './http'
import type {
  ArticleAsset,
  ArticleDetail,
  ArticleListQuery,
  ArticleListResponse,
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

export function listArticleVersions(articleId: string) {
  return requestJson<ArticleVersion[]>(`/api/articles/${articleId}/versions`)
}

export function listArticleAssets(articleId: string) {
  return requestJson<ArticleAsset[]>(`/api/articles/${articleId}/assets`)
}
