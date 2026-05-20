from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ArticleStatus, ArticleVersionStatus


class ArticleListItem(BaseModel):
    id: str
    title: str | None
    topic: str
    status: ArticleStatus
    current_version_id: str | None
    latest_run_id: str | None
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
    asset_count: int
    created_at: datetime
    updated_at: datetime


class ArticleUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)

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
