export type ArticleStatus = 'draft' | 'generating' | 'completed' | 'archived'
export type ArticleVersionStatus = 'draft' | 'completed' | 'exporting'
export type ArticleListActionKind =
  | 'continue_title'
  | 'continue_outline'
  | 'view_progress'
  | 'edit'
  | 'view_failed'
  | 'view_cancelled'

export interface ArticleListItem {
  id: string
  title: string | null
  topic: string
  status: ArticleStatus
  current_version_id: string | null
  latest_run_id: string | null
  latest_run_status?: string | null
  display_status?: string
  progress_percent?: number | null
  action_kind?: ArticleListActionKind
  asset_count: number
  updated_at: string
}

export interface ArticleListResponse {
  items: ArticleListItem[]
  total: number
  page: number
  page_size: number
}

export interface ArticleStatusResponse {
  id: string
  status: ArticleStatus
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
  latest_run_status?: string | null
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

export type ArticleAssistAction =
  | 'optimize'
  | 'rewrite'
  | 'expand'
  | 'shorten'
  | 'change_tone'
  | 'make_title'
  | 'improve_intro'
  | 'improve_conclusion'
  | 'custom'

export interface ArticleAssistSelection {
  text: string
  block_ids: string[]
  anchor_hash?: string | null
  start_offset?: number | null
  end_offset?: number | null
}

export interface ArticleAssistantActionRequest {
  version_id?: string | null
  action: ArticleAssistAction
  selection: ArticleAssistSelection
  instruction?: string | null
  tone?: string | null
  output_mode: 'suggestion'
}

export interface ArticleAssistantSuggestion {
  suggestion_id: string
  article_id: string
  version_id: string | null
  action: ArticleAssistAction
  status: 'ready' | 'applied' | 'rejected' | 'failed'
  original_text: string
  suggested_text: string
  change_summary: string
  patch: Record<string, unknown>
  risk_flags: string[]
  usage: Record<string, unknown>
}

export interface ArticleAssistantApplyRequest {
  base_version_id?: string | null
  content_markdown: string
  content_json?: Record<string, unknown> | null
}

export interface ArticleVersionCreateRequest {
  base_version_id: string
  title?: string | null
  content_markdown: string
  content_json?: Record<string, unknown> | null
  save_reason: 'manual_edit' | 'ai_assistant' | 'asset_revision' | 'autosave'
}

export interface ArticleVersionCreatedResponse {
  article_id: string
  version_id: string
  version_no: number
  status: ArticleVersionStatus
}

export interface AssetRevisionRequest {
  article_id: string
  version_id?: string | null
  action: 'replace_search' | 'regenerate' | 'edit_image' | 'change_provider' | 'move' | 'detach'
  instruction?: string | null
  provider_preference?: string[]
  target_block_id?: string | null
  paragraph_index?: number | null
  aspect_ratio?: string | null
}

export interface AssetRevisionResponse {
  asset_revision_id: string
  asset_id: string | null
  article_id?: string | null
  version_id?: string | null
  status: 'ready' | 'applied' | 'failed'
  preview_url: string | null
  caption: string | null
  metadata: Record<string, unknown>
}
