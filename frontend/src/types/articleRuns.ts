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
export type ArticleStylePreset =
  | 'default'
  | 'practical_guide'
  | 'deep_analysis'
  | 'story_insight'
  | 'opinion_column'
  | 'case_review'
  | 'light_social'

export interface ResolvedArticleStyle {
  id: ArticleStylePreset | string
  label: string
  version: string
  source: 'default' | 'user_selected' | 'legacy_default' | string
}

export type ArticleRunStatus =
  | 'created'
  | 'running'
  | 'waiting_title'
  | 'waiting_outline'
  | 'waiting_asset_plan'
  | 'generating_body'
  | 'generating_assets'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface ArticleRunCreateRequest {
  topic: string
  audience?: string | null
  tone?: string | null
  article_style?: ArticleStylePreset
  style_source?: string
  style_profile_snapshot?: Record<string, unknown>
  target_platform?: string
  expected_length?: number
  visual_preference?: VisualStrategy[]
  hitl_mode?: HitlMode
  asset_plan_review?: boolean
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

export type AgentExecutionStatus = 'RUNNING' | 'SUCCESS' | 'FAILED'

export interface AgentExecutionLogItem {
  id: string
  run_id: string
  agent_name: string
  node_name: string
  attempt: number
  status: AgentExecutionStatus
  start_time: string
  end_time: string | null
  duration_ms: number | null
  model: string | null
  provider: string | null
  prompt_version: string | null
  prompt_hash: string | null
  input_summary: string | null
  output_summary: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cost_usd: string | null
  error_code: string | null
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface AgentExecutionLogSummary {
  total_agents: number
  running_count: number
  success_count: number
  failed_count: number
  total_duration_ms: number
  slowest_agent: string | null
  first_started_at: string | null
  last_finished_at: string | null
}

export interface AgentExecutionLogResponse {
  run_id: string
  summary: AgentExecutionLogSummary
  items: AgentExecutionLogItem[]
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

export interface VisualAssetPlanSlot {
  slot_id: string
  enabled?: boolean
  section_id: string
  target_block_id: string
  paragraph_index: number
  anchor_hash: string
  paragraph_excerpt?: string | null
  visual_intent: string
  visual_type:
    | 'real_photo'
    | 'generated_image'
    | 'diagram'
    | 'icon'
    | 'chart'
    | 'concept_svg'
    | 'humor_meme'
  placement_kind: 'hero' | 'inline' | 'section_end'
  insertion_rule: 'after_paragraph' | 'after_heading' | 'after_list' | 'section_end'
  search_queries: string[]
  generation_prompt: string
  negative_prompt?: string | null
  alt_text: string
  caption: string
  provider_preference: VisualStrategy[]
  aspect_ratio: string
  must_include?: string[]
  must_avoid?: string[]
  format_preference?: string[]
  license_policy?: string | null
  publish_context?: string | null
  match_threshold?: number
  priority: number
  intent_tags?: string[]
  risk_level?: 'low' | 'medium' | 'high'
  style_preset?: string | null
  provider_constraints?: Record<string, unknown>
}

export interface ResumeAssetPlanRequest {
  decision: 'approve' | 'skip'
  slots: VisualAssetPlanSlot[]
  feedback?: string | null
}

export interface ReviseAssetPlanRequest {
  base_plan_id?: string | null
  instruction: string
  max_slots?: number | null
}

export interface AssetPlanRevisionResponse {
  run_id: string
  asset_plan: {
    slots: VisualAssetPlanSlot[]
  }
  change_summary: string
}
