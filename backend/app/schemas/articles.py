from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus

ArticleListActionKind = Literal[
    "continue_title",
    "continue_outline",
    "view_progress",
    "edit",
    "view_failed",
    "view_cancelled",
]


class ArticleListItem(BaseModel):
    id: str
    title: str | None
    topic: str
    status: ArticleStatus
    current_version_id: str | None
    latest_run_id: str | None
    latest_run_status: RunStatus | None = None
    display_status: str
    progress_percent: int | None = None
    action_kind: ArticleListActionKind
    asset_count: int
    updated_at: datetime


class ArticleListResponse(BaseModel):
    items: list[ArticleListItem]
    total: int
    page: int
    page_size: int


class ArticleVersionRead(BaseModel):
    id: str
    article_id: str
    version_no: int
    title: str | None
    outline: dict[str, Any] | list[Any] | None
    content_json: dict[str, Any] | None
    content_markdown: str | None
    status: ArticleVersionStatus
    created_by: str
    created_at: datetime


class ArticleDetail(BaseModel):
    id: str
    title: str | None
    topic: str
    status: ArticleStatus
    current_version_id: str | None
    current_version: ArticleVersionRead | None
    latest_run_id: str | None
    latest_run_status: RunStatus | None = None
    asset_count: int
    created_at: datetime
    updated_at: datetime


class ArticleUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)

    model_config = ConfigDict(extra="forbid")


class ArticleVersionCreateRequest(BaseModel):
    base_version_id: str = Field(..., min_length=1, max_length=40)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content_markdown: str = Field(..., min_length=1)
    content_json: dict[str, Any] | None = None
    save_reason: Literal["manual_edit", "ai_assistant", "asset_revision", "autosave"] = (
        "manual_edit"
    )

    model_config = ConfigDict(extra="forbid")


class ArticleStatusResponse(BaseModel):
    id: str
    status: ArticleStatus


class ArticleAssetRead(BaseModel):
    id: str
    article_id: str | None
    run_id: str | None
    provider: str
    asset_type: str
    title: str | None
    prompt: str | None
    source_url: str | None
    storage_url: str | None
    section_id: str | None = None
    target_block_id: str | None = None
    paragraph_index: int | None = None
    placement_kind: str | None = None
    match_score: int | None = None
    selected_reason: str | None = None
    metadata: dict[str, Any]
    created_at: datetime


ArticleAssistAction = Literal[
    "optimize",
    "rewrite",
    "expand",
    "shorten",
    "change_tone",
    "make_title",
    "improve_intro",
    "improve_conclusion",
    "custom",
]


class ArticleAssistSelection(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    block_ids: list[str] = Field(default_factory=list, max_length=20)
    anchor_hash: str | None = Field(default=None, max_length=120)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)

    model_config = ConfigDict(extra="forbid")


class ArticleAssistantActionCreate(BaseModel):
    version_id: str | None = Field(default=None, max_length=40)
    action: ArticleAssistAction
    selection: ArticleAssistSelection
    instruction: str | None = Field(default=None, max_length=1000)
    tone: str | None = Field(default=None, max_length=80)
    output_mode: Literal["suggestion"] = "suggestion"

    model_config = ConfigDict(extra="forbid")


class ArticleAssistantSuggestionRead(BaseModel):
    suggestion_id: str
    article_id: str
    version_id: str | None
    action: ArticleAssistAction
    status: Literal["ready", "applied", "rejected", "failed"]
    original_text: str
    suggested_text: str
    change_summary: str
    patch: dict[str, Any]
    risk_flags: list[str]
    usage: dict[str, Any]


class ArticleAssistantApplyRequest(BaseModel):
    base_version_id: str | None = Field(default=None, max_length=40)
    content_markdown: str = Field(..., min_length=1)
    content_json: dict[str, Any] | None = None

    model_config = ConfigDict(extra="forbid")


class ArticleVersionCreatedResponse(BaseModel):
    article_id: str
    version_id: str
    version_no: int
    status: ArticleVersionStatus


class AssetRevisionRequest(BaseModel):
    article_id: str = Field(..., min_length=1, max_length=40)
    version_id: str | None = Field(default=None, max_length=40)
    action: Literal[
        "replace_search",
        "regenerate",
        "edit_image",
        "change_provider",
        "move",
        "detach",
    ]
    instruction: str | None = Field(default=None, max_length=1000)
    provider_preference: list[str] = Field(default_factory=list, max_length=8)
    target_block_id: str | None = Field(default=None, max_length=120)
    paragraph_index: int | None = Field(default=None, ge=0, le=500)
    aspect_ratio: str | None = Field(default=None, max_length=20)

    model_config = ConfigDict(extra="forbid")


class AssetRevisionResponse(BaseModel):
    asset_revision_id: str
    asset_id: str | None
    article_id: str | None = None
    version_id: str | None = None
    status: Literal["ready", "applied", "failed"]
    preview_url: str | None
    caption: str | None
    metadata: dict[str, Any]
