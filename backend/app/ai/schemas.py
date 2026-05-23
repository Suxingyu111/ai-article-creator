from typing import Literal

from pydantic import BaseModel, Field


class TitleBrief(BaseModel):
    topic: str
    audience: str | None = None
    angle: str
    tone: str | None = None


class TitleCandidate(BaseModel):
    id: str
    title: str
    style: str
    reason: str
    pain_point: str | None = None
    suspense_hook: str | None = None
    promise: str | None = None
    clickbait_risk: Literal["low", "medium", "high"] = "low"
    attraction_score: int = Field(ge=0, le=100)
    relevance_score: int = Field(ge=0, le=100)


class TitleResult(BaseModel):
    brief: TitleBrief
    candidates: list[TitleCandidate] = Field(min_length=1)
    recommended_candidate_id: str


class OutlineSection(BaseModel):
    id: str
    title: str
    goal: str
    key_points: list[str]
    expected_words: int
    visual_hint: str | None = None
    pacing: str | None = None
    reader_emotion: str | None = None
    example_seed: str | None = None
    fact_need: str | None = None
    image_role: str | None = None


class OutlineResult(BaseModel):
    outline: list[OutlineSection] = Field(min_length=1)
    summary: str


class BodySection(BaseModel):
    section_id: str
    title: str
    markdown: str
    word_count: int


class BodyResult(BaseModel):
    sections: list[BodySection]
    full_markdown: str


class AssetSlot(BaseModel):
    id: str
    section_id: str
    insert_after_heading: str
    intent: str
    provider: str
    query: str
    alt_text: str
    caption: str
    priority: int


class AssetPlan(BaseModel):
    slots: list[AssetSlot]


class MarkdownSemanticBlock(BaseModel):
    block_id: str
    section_id: str
    section_title: str
    block_type: Literal["heading", "paragraph", "list", "blockquote", "code", "image"]
    paragraph_index: int | None = None
    text: str
    excerpt: str
    anchor_hash: str
    start_offset: int
    end_offset: int
    word_count: int


class VisualSlotPlan(BaseModel):
    slot_id: str
    section_id: str
    target_block_id: str
    paragraph_index: int
    anchor_hash: str
    paragraph_excerpt: str
    visual_intent: str
    visual_type: Literal[
        "real_photo",
        "generated_image",
        "diagram",
        "icon",
        "chart",
        "concept_svg",
        "humor_meme",
    ]
    placement_kind: Literal["hero", "inline", "section_end"]
    insertion_rule: Literal["after_paragraph", "after_heading", "after_list", "section_end"]
    search_queries: list[str] = Field(min_length=1)
    generation_prompt: str
    negative_prompt: str | None = None
    alt_text: str
    caption: str
    provider_preference: list[str] = Field(min_length=1)
    aspect_ratio: str = "16:9"
    must_include: list[str] = Field(default_factory=list)
    must_avoid: list[str] = Field(default_factory=list)
    format_preference: list[str] = Field(default_factory=list)
    license_policy: str | None = None
    publish_context: str | None = None
    match_threshold: int = Field(default=75, ge=0, le=100)
    priority: int
    intent_tags: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    style_preset: str | None = None
    image_role: str | None = None
    concreteness_level: str | None = None
    acceptable_asset_kinds: list[str] = Field(default_factory=list)
    must_include_entities: list[str] = Field(default_factory=list)
    must_include_concepts: list[str] = Field(default_factory=list)
    forbidden_generic_terms: list[str] = Field(default_factory=list)
    search_queries_zh: list[str] = Field(default_factory=list)
    search_queries_en: list[str] = Field(default_factory=list)
    svg_allowed: bool | None = None
    svg_allowed_reason: str | None = None
    skip_if_low_relevance: bool = True
    provider_constraints: dict = Field(default_factory=dict)


class VisualAssetPlan(BaseModel):
    slots: list[VisualSlotPlan]


class AssetCandidate(BaseModel):
    candidate_id: str
    slot_id: str
    provider: str
    asset_type: str
    preview_url: str | None = None
    source_url: str | None = None
    source_title: str | None = None
    source_alt: str | None = None
    author_name: str | None = None
    author_url: str | None = None
    width: int | None = None
    height: int | None = None
    avg_color: str | None = None
    content_type: str | None = None
    license_title: str | None = None
    license_url: str | None = None
    attribution_required: bool = False
    attribution_text: str | None = None
    safety_labels: list[str] = Field(default_factory=list)
    provider_health_snapshot: dict = Field(default_factory=dict)
    provider_score: int | None = Field(default=None, ge=0, le=100)
    risk_flags: list[str] = Field(default_factory=list)
    raw_metadata: dict = Field(default_factory=dict)


class AssetMatchAssessment(BaseModel):
    candidate_id: str
    slot_id: str
    semantic_score: int = Field(ge=0, le=100)
    visual_quality_score: int = Field(ge=0, le=100)
    placement_fit_score: int = Field(ge=0, le=100)
    source_reliability_score: int = Field(ge=0, le=100)
    duplication_penalty: int = Field(default=0, ge=0, le=100)
    final_score: int = Field(ge=0, le=100)
    passed: bool
    selected_reason: str | None = None
    rejected_reason: str | None = None


class SelectedAssetCandidate(BaseModel):
    candidate: AssetCandidate
    assessment: AssetMatchAssessment


class AssetPlacementResult(BaseModel):
    slot_id: str
    asset_id: str
    section_id: str
    target_block_id: str
    paragraph_index: int
    anchor_hash: str
    insert_after_block_id: str
    markdown: str
    placement_reason: str
    match_score: int = Field(ge=0, le=100)


class ComposedArticle(BaseModel):
    content_markdown: str
    content_json: dict
    warnings: list[str] = Field(default_factory=list)
