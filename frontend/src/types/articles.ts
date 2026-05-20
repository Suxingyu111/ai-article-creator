export type ArticleStatus = 'draft' | 'generating' | 'completed' | 'archived'
export type ArticleVersionStatus = 'draft' | 'completed' | 'exporting'

export interface ArticleListItem {
  id: string
  title: string | null
  topic: string
  status: ArticleStatus
  current_version_id: string | null
  latest_run_id: string | null
  asset_count: number
  updated_at: string
}

export interface ArticleListResponse {
  items: ArticleListItem[]
  total: number
  page: number
  page_size: number
}

export interface ArticleVersion {
  id: string
  article_id: string
  version_no: number
  title: string | null
  outline: unknown
  content_json: Record<string, unknown> | null
  content_markdown: string | null
  status: ArticleVersionStatus
  created_by: string
  created_at: string
}

export interface ArticleDetail {
  id: string
  title: string | null
  topic: string
  status: ArticleStatus
  current_version_id: string | null
  current_version: ArticleVersion | null
  latest_run_id: string | null
  asset_count: number
  created_at: string
  updated_at: string
}

export interface ArticleListQuery {
  status?: ArticleStatus | null
  keyword?: string | null
  page?: number
  page_size?: number
}

export interface ArticleAsset {
  id: string
  article_id: string | null
  run_id: string | null
  provider: string
  asset_type: string
  title: string | null
  prompt: string | null
  source_url: string | null
  storage_url: string | null
  section_id?: string | null
  target_block_id?: string | null
  paragraph_index?: number | null
  placement_kind?: string | null
  match_score?: number | null
  selected_reason?: string | null
  metadata: Record<string, unknown>
  created_at: string
}
