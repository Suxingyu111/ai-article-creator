from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import RunStatus
from app.services.editorial.style_presets import ArticleStylePreset

VisualStrategy = Literal[
    "pexels",
    "unsplash",
    "pixabay",
    "openverse",
    "nano_banana",
    "openai_image",
    "mermaid",
    "iconify",
    "local_meme_template",
    "imgflip",
    "bing_meme",
    "giphy",
    "svg",
]
HitlMode = Literal["auto", "required"]


class ArticleRunCreate(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    audience: str | None = Field(default=None, max_length=120)
    tone: str | None = Field(default=None, max_length=80)
    article_style: ArticleStylePreset = "default"
    target_platform: str = Field(default="wechat_longform", max_length=64)
    expected_length: int = Field(default=3000, ge=500, le=10000)
    visual_preference: list[VisualStrategy] = Field(default_factory=list, max_length=16)
    hitl_mode: HitlMode = "required"
    asset_plan_review: bool = False

    model_config = ConfigDict(extra="forbid")


class ArticleRunCreated(BaseModel):
    run_id: str
    article_id: str
    status: RunStatus
    events_url: str


class ArticleRunDetail(BaseModel):
    run_id: str
    article_id: str
    topic: str
    title: str | None
    status: RunStatus
    input: dict[str, Any]
    selected_title: str | None
    approved_outline: list[dict[str, Any]] | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    error_code: str | None
    error_message: str | None


class ArticleRunStatusResponse(BaseModel):
    run_id: str
    article_id: str
    status: RunStatus


class ResumeTitleRequest(BaseModel):
    selected_title: str = Field(..., min_length=2, max_length=200)
    source_candidate_id: str | None = Field(default=None, max_length=80)
    user_edited: bool = False
    feedback: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")


class OutlineItem(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    goal: str | None = Field(default=None, max_length=500)
    expected_words: int | None = Field(default=None, ge=50, le=5000)

    model_config = ConfigDict(extra="allow")


class ResumeOutlineRequest(BaseModel):
    outline: list[OutlineItem] = Field(..., min_length=1, max_length=30)
    feedback: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")


class ResumeAssetPlanSlot(BaseModel):
    slot_id: str = Field(..., min_length=1, max_length=120)
    enabled: bool = True
    section_id: str = Field(..., min_length=1, max_length=120)
    target_block_id: str = Field(..., min_length=1, max_length=120)
    paragraph_index: int = Field(..., ge=0, le=500)
    anchor_hash: str = Field(..., min_length=1, max_length=120)
    paragraph_excerpt: str | None = Field(default=None, max_length=1000)
    visual_intent: str = Field(..., min_length=1, max_length=1000)
    visual_type: Literal[
        "real_photo",
        "generated_image",
        "diagram",
        "icon",
        "chart",
        "concept_svg",
        "humor_meme",
    ]
    placement_kind: Literal["hero", "inline", "section_end"] = "inline"
    insertion_rule: Literal["after_paragraph", "after_heading", "after_list", "section_end"] = (
        "after_paragraph"
    )
    search_queries: list[str] = Field(..., min_length=1, max_length=8)
    generation_prompt: str = Field(..., min_length=1, max_length=2000)
    negative_prompt: str | None = Field(default=None, max_length=1000)
    alt_text: str = Field(..., min_length=1, max_length=255)
    caption: str = Field(..., min_length=1, max_length=500)
    provider_preference: list[VisualStrategy] = Field(..., min_length=1, max_length=8)
    aspect_ratio: str = Field(default="16:9", max_length=20)
    must_include: list[str] = Field(default_factory=list, max_length=12)
    must_avoid: list[str] = Field(default_factory=list, max_length=12)
    format_preference: list[str] = Field(default_factory=list, max_length=8)
    license_policy: str | None = Field(default=None, max_length=120)
    publish_context: str | None = Field(default=None, max_length=120)
    match_threshold: int = Field(default=75, ge=0, le=100)
    priority: int = Field(default=1, ge=1, le=100)
    intent_tags: list[str] = Field(default_factory=list, max_length=12)
    risk_level: Literal["low", "medium", "high"] = "low"
    style_preset: str | None = Field(default=None, max_length=120)
    image_role: str | None = Field(default=None, max_length=80)
    concreteness_level: str | None = Field(default=None, max_length=80)
    acceptable_asset_kinds: list[str] = Field(default_factory=list, max_length=8)
    must_include_entities: list[str] = Field(default_factory=list, max_length=12)
    must_include_concepts: list[str] = Field(default_factory=list, max_length=12)
    forbidden_generic_terms: list[str] = Field(default_factory=list, max_length=12)
    search_queries_zh: list[str] = Field(default_factory=list, max_length=8)
    search_queries_en: list[str] = Field(default_factory=list, max_length=8)
    svg_allowed: bool | None = None
    svg_allowed_reason: str | None = Field(default=None, max_length=300)
    skip_if_low_relevance: bool = True
    provider_constraints: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")


class ResumeAssetPlanRequest(BaseModel):
    decision: Literal["approve", "skip"] = "approve"
    slots: list[ResumeAssetPlanSlot] = Field(default_factory=list, max_length=30)
    feedback: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")


class ReviseAssetPlanRequest(BaseModel):
    base_plan_id: str | None = Field(default=None, max_length=120)
    instruction: str = Field(..., min_length=1, max_length=1000)
    max_slots: int | None = Field(default=None, ge=0, le=30)

    model_config = ConfigDict(extra="forbid")


class AssetPlanRevisionResponse(BaseModel):
    run_id: str
    asset_plan: dict[str, Any]
    change_summary: str
