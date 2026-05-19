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
