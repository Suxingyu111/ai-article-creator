from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

QualityStage = Literal[
    "brief",
    "title",
    "outline",
    "body_section",
    "body",
    "claims",
    "visual_plan",
    "vision",
    "final",
]


class EditorialBrief(BaseModel):
    topic: str
    audience: str
    tone: str
    target_platform: str
    expected_length: int
    article_style: str = "default"
    style_label: str = "默认智能风格"
    style_version: str = "style_v1"
    reader_pain_points: list[str] = Field(default_factory=list)
    reader_motivations: list[str] = Field(default_factory=list)
    content_promise: str
    authenticity_guidelines: list[str] = Field(default_factory=list)
    style_guidelines: list[str] = Field(default_factory=list)


class OpeningHook(BaseModel):
    technique: Literal["daily_scene", "question", "contrast"]
    scene: str
    reader_emotion: str
    avoid_openings: list[str] = Field(default_factory=list)


class ReaderJourneyStep(BaseModel):
    stage: Literal["pain", "trust", "insight", "method", "example", "reflection"]
    reader_question: str
    article_job: str
    target_effect: str


class ClosingReflection(BaseModel):
    insight: str
    action_suggestion: str
    interaction_question: str


class ReaderJourneyPlan(BaseModel):
    opening_hook: OpeningHook
    steps: list[ReaderJourneyStep] = Field(min_length=1)
    closing_reflection: ClosingReflection


class EditorialQualityReport(BaseModel):
    stage: QualityStage
    passed: bool
    score: int = Field(ge=0, le=100)
    issue_codes: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    repair_suggestions: list[str] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)


class SectionQualityReport(BaseModel):
    section_id: str
    title: str
    passed: bool
    score: int = Field(ge=0, le=100)
    issue_codes: list[str] = Field(default_factory=list)
    repair_suggestions: list[str] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)


class BodyQualityReport(EditorialQualityReport):
    section_reports: list[SectionQualityReport] = Field(default_factory=list)


class ClaimItem(BaseModel):
    claim_id: str
    section_id: str | None = None
    text: str
    risk_level: Literal["low", "medium", "high"]
    reason: str
    source_required: bool = False
    status: Literal["unresolved", "handled", "verified"] = "unresolved"
    action: Literal["keep", "needs_source", "downgrade", "remove"] = "keep"


class ClaimLedger(BaseModel):
    items: list[ClaimItem] = Field(default_factory=list)
    high_risk_count: int = 0
    unresolved_high_risk_count: int = 0


class VisualSlotNarrativeReport(BaseModel):
    slot_id: str
    passed: bool
    score: int = Field(ge=0, le=100)
    story_role: str
    issue_codes: list[str] = Field(default_factory=list)
    repair_suggestions: list[str] = Field(default_factory=list)


class VisualNarrativeReport(EditorialQualityReport):
    slot_reports: list[VisualSlotNarrativeReport] = Field(default_factory=list)


class VisionQualityResult(BaseModel):
    passed: bool
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(default_factory=list)
    required_entities_present: bool
    forbidden_entities_absent: bool
    story_role_match: bool
    watermark_or_text_risk: Literal["low", "medium", "high"]
    action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]


class FinalEditorialQualityReport(EditorialQualityReport):
    dimension_scores: dict[str, int] = Field(default_factory=dict)
    blocking_issue_codes: list[str] = Field(default_factory=list)


class RepairHistoryItem(BaseModel):
    stage: QualityStage
    reason: str
    attempt: int
    action: str
    section_id: str | None = None
    slot_id: str | None = None
