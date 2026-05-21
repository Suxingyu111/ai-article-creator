export type VisualStrategy =
  | 'pexels'
  | 'unsplash'
  | 'pixabay'
  | 'openverse'
  | 'nano_banana'
  | 'openai_image'
  | 'mermaid'
  | 'iconify'
  | 'local_meme_template'
  | 'imgflip'
  | 'bing_meme'
  | 'giphy'
  | 'svg'
export type HitlMode = 'auto' | 'required'

export type ArticleRunStatus =
  | 'created'
  | 'running'
  | 'waiting_title'
  | 'waiting_outline'
  | 'generating_body'
  | 'generating_assets'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface ArticleRunCreateRequest {
  topic: string
  audience?: string | null
  tone?: string | null
  target_platform?: string
  expected_length?: number
  visual_preference?: VisualStrategy[]
  hitl_mode?: HitlMode
}

export interface ArticleRunCreatedResponse {
  run_id: string
  article_id: string
  status: 'created'
  events_url: string
}

export interface ArticleRunDetail {
  run_id: string
  article_id: string
  topic: string
  title: string | null
  status: ArticleRunStatus
  input: ArticleRunCreateRequest
  selected_title: string | null
  approved_outline: OutlineItem[] | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
  error_code: string | null
  error_message: string | null
}

export interface ArticleRunEvent {
  id: string
  run_id: string
  event: string
  sequence: number
  created_at: string
  data: Record<string, unknown>
}

export interface TitleCandidate {
  id: string
  title: string
  style: string
  reason: string
  attraction_score: number
  relevance_score: number
}

export interface ResumeTitleRequest {
  selected_title: string
  source_candidate_id?: string | null
  user_edited?: boolean
  feedback?: string | null
}

export interface OutlineItem {
  id?: string
  title: string
  goal?: string | null
  key_points?: string[]
  expected_words?: number | null
  visual_hint?: string | null
}

export interface ResumeOutlineRequest {
  outline: OutlineItem[]
  feedback?: string | null
}

export interface ArticleRunStatusResponse {
  run_id: string
  article_id: string
  status: ArticleRunStatus
}
