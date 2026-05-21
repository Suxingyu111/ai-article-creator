from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import RunStatus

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
    target_platform: str = Field(default="wechat_longform", max_length=64)
    expected_length: int = Field(default=3000, ge=500, le=10000)
    visual_preference: list[VisualStrategy] = Field(default_factory=list, max_length=16)
    hitl_mode: HitlMode = "auto"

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
