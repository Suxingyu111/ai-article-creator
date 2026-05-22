from __future__ import annotations

import re
from statistics import mean

from app.ai.editorial_schemas import (
    BodyQualityReport,
    ClaimLedger,
    EditorialBrief,
    EditorialQualityReport,
    FinalEditorialQualityReport,
    ReaderJourneyPlan,
    RepairHistoryItem,
    SectionQualityReport,
    VisualNarrativeReport,
)
from app.ai.schemas import BodyResult, OutlineResult, TitleResult

CLICKBAIT_WORDS = ("震惊", "逆天", "爆火", "封神", "立刻", "100倍", "暴涨", "所有人")
PAIN_WORDS = ("痛", "焦虑", "停止", "别再", "为什么", "怎么", "如何", "问题", "难", "收藏")
PROMISE_WORDS = ("行动", "方法", "步骤", "清单", "路径", "系统", "实践", "做到")
GENERIC_OPENINGS = ("随着时代的发展", "近年来", "在当今社会", "众所周知")
EXAMPLE_WORDS = (
    "比如",
    "例如",
    "你可能",
    "我的做法",
    "场景",
    "案例",
    "清单",
    "会议",
    "下周",
    "明天",
)
POINT_WORDS = ("真正的问题", "关键", "我认为", "不是", "而是", "本质")
ACTION_WORDS = ("先", "再", "步骤", "行动", "任务", "清单", "尝试", "打开")
ABSTRACT_WORDS = ("赋能", "闭环", "价值", "复利", "增长", "生态", "效率", "趋势")


class TitleQualityGate:
    def check(self, *, title_result: TitleResult, brief: EditorialBrief) -> EditorialQualityReport:
        candidate = _selected_title_candidate(title_result)
        title = candidate.title
        score = int(mean([candidate.attraction_score, candidate.relevance_score]))
        issues: list[str] = []
        strengths: list[str] = []
        suggestions: list[str] = []

        if any(word in title for word in CLICKBAIT_WORDS):
            issues.append("clickbait_risk")
            suggestions.append("去掉夸张词和无法兑现的绝对承诺。")
            score -= 28
        if not any(word in title for word in PAIN_WORDS):
            issues.append("pain_point_missing")
            suggestions.append("标题前半句补读者痛点或真实问题。")
            score -= 14
        else:
            strengths.append("标题包含读者痛点或问题钩子")
        if not any(word in title for word in PROMISE_WORDS):
            issues.append("reader_promise_missing")
            suggestions.append("标题补充读者看完能得到的行动承诺。")
            score -= 10
        else:
            strengths.append("标题包含行动承诺")
        if len(title) > 34:
            issues.append("title_too_long")
            suggestions.append("压缩标题，优先保留痛点、悬念和行动承诺。")
            score -= 6
        if brief.topic[:4] and brief.topic[:4] not in title:
            issues.append("topic_signal_weak")
            score -= 5
        if brief.article_style == "practical_guide" and not any(
            word in title for word in ("方法", "步骤", "清单", "指南", "行动", "路径")
        ):
            issues.append("method_signal_missing")
            suggestions.append("实用方法型标题需要明确方法、步骤、清单或行动承诺。")
            score -= 10
        if brief.article_style == "deep_analysis" and any(
            word in title for word in ("彻底", "必然", "100%", "全都", "一定")
        ):
            issues.append("analysis_boundary_missing")
            suggestions.append("深度分析型标题应降低绝对化表达，补充机制或边界。")
            score -= 12
        if brief.article_style == "story_insight" and not any(
            word in title for word in ("我", "一次", "故事", "场景", "重新理解")
        ):
            issues.append("story_signal_missing")
            suggestions.append("故事洞察型标题可以补具体场景、经历或转折。")
            score -= 8

        score = _clamp(score)
        return EditorialQualityReport(
            stage="title",
            passed=score >= 75 and "clickbait_risk" not in issues,
            score=score,
            issue_codes=issues,
            strengths=strengths,
            repair_suggestions=suggestions,
            metrics={"title_length": len(title), "recommended_candidate_id": candidate.id},
        )


class OutlineQualityGate:
    def check(
        self,
        *,
        outline_result: OutlineResult,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
    ) -> EditorialQualityReport:
        issues: list[str] = []
        suggestions: list[str] = []
        strengths: list[str] = []
        score = 88
        all_text = " ".join(
            [
                outline_result.summary,
                *(section.title for section in outline_result.outline),
                *(section.goal for section in outline_result.outline),
                *(
                    " ".join(section.key_points)
                    for section in outline_result.outline
                    if section.key_points
                ),
            ]
        )

        if len(outline_result.outline) < 2 and brief.expected_length >= 1800:
            issues.append("layering_insufficient")
            suggestions.append("补足痛点、观点、方法或实例层次。")
            score -= 8
        if not any(word in all_text for word in EXAMPLE_WORDS):
            issues.append("example_missing")
            suggestions.append("至少安排一个具体场景、案例或日常动作。")
            score -= 16
        else:
            strengths.append("大纲包含实例或场景要求")
        if not any(word in all_text for word in ACTION_WORDS):
            issues.append("method_missing")
            suggestions.append("增加可执行步骤或行动清单。")
            score -= 12
        else:
            strengths.append("大纲包含行动路径")
        if not any(section.visual_hint for section in outline_result.outline):
            issues.append("visual_hint_missing")
            suggestions.append("给关键章节补配图提示。")
            score -= 5
        if not journey.steps:
            issues.append("journey_missing")
            score -= 8
        if brief.article_style == "practical_guide" and not any(
            word in all_text for word in ("步骤", "清单", "行动")
        ):
            issues.append("method_missing")
            suggestions.append("实用方法型大纲必须包含步骤、清单或行动章节。")
            score -= 14
        if brief.article_style == "deep_analysis" and not any(
            word in all_text for word in ("边界", "风险", "限制")
        ):
            issues.append("analysis_boundary_missing")
            suggestions.append("深度分析型大纲需要补边界、限制或风险章节。")
            score -= 12
        if brief.article_style == "case_review" and not any(
            word in all_text for word in ("复盘", "教训", "可复用")
        ):
            issues.append("lesson_missing")
            suggestions.append("案例复盘型大纲需要补复盘教训和可复用清单。")
            score -= 12

        return EditorialQualityReport(
            stage="outline",
            passed=_clamp(score) >= 75,
            score=_clamp(score),
            issue_codes=issues,
            strengths=strengths,
            repair_suggestions=suggestions,
            metrics={"section_count": len(outline_result.outline)},
        )


class BodyQualityGate:
    def check(
        self,
        *,
        body_result: BodyResult,
        outline_result: OutlineResult,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
    ) -> BodyQualityReport:
        section_reports = [
            self._check_section(section) for section in body_result.sections
        ]
        issues: list[str] = []
        suggestions: list[str] = []
        strengths: list[str] = []
        score = int(mean([report.score for report in section_reports])) if section_reports else 0
        opening = _first_paragraph(body_result.full_markdown)
        closing = _last_paragraph(body_result.full_markdown)

        if any(opening.startswith(value) for value in GENERIC_OPENINGS):
            issues.append("generic_opening")
            suggestions.append("把开篇改成读者熟悉的日常经历或具体瞬间。")
            score -= 14
        else:
            strengths.append("开篇没有使用宏大背景套话")
        if not any(mark in closing for mark in ("？", "?", "你", "评论", "哪一条", "试试")):
            issues.append("closing_interaction_missing")
            suggestions.append("结尾补一个走心感悟、轻量行动和互动问题。")
            score -= 10
        else:
            strengths.append("结尾包含互动或行动提示")
        if len(outline_result.outline) != len(body_result.sections):
            issues.append("outline_body_mismatch")
            score -= 6
        if not journey.closing_reflection.interaction_question:
            issues.append("journey_closing_missing")
            score -= 4
        if brief.article_style == "practical_guide" and not any(
            word in body_result.full_markdown for word in ("步骤", "清单", "先", "再")
        ):
            issues.append("method_missing")
            suggestions.append("实用方法型正文需要补可执行步骤或清单。")
            score -= 12
        if brief.article_style == "story_insight" and any(
            opening.startswith(value) for value in GENERIC_OPENINGS
        ):
            suggestions.append("故事洞察型必须用具体场景开篇。")
        if brief.article_style == "light_social" and max(
            (len(part.strip()) for part in re.split(r"\n{2,}", body_result.full_markdown)),
            default=0,
        ) > 220:
            issues.append("paragraph_too_long")
            suggestions.append("轻松口语型需要进一步拆短段落。")
            score -= 8

        for report in section_reports:
            for issue in report.issue_codes:
                if issue not in issues:
                    issues.append(issue)
            suggestions.extend(report.repair_suggestions[:2])

        score = _clamp(score)
        return BodyQualityReport(
            stage="body",
            passed=score >= 75 and "generic_opening" not in issues,
            score=score,
            issue_codes=issues,
            strengths=strengths,
            repair_suggestions=_dedupe(suggestions),
            metrics={
                "section_count": len(body_result.sections),
                "opening_length": len(opening),
                "closing_length": len(closing),
                "expected_length": brief.expected_length,
            },
            section_reports=section_reports,
        )

    def _check_section(self, section) -> SectionQualityReport:
        text = _strip_markdown(section.markdown)
        paragraphs = [part.strip() for part in re.split(r"\n{2,}", text) if part.strip()]
        score = 90
        issues: list[str] = []
        suggestions: list[str] = []

        if not any(word in text for word in EXAMPLE_WORDS):
            issues.append("example_missing")
            suggestions.append("补一个读者熟悉的场景、例子或动作。")
            score -= 18
        if not any(word in text for word in POINT_WORDS):
            issues.append("point_missing")
            suggestions.append("补一句可被读者记住的核心观点。")
            score -= 12
        if not any(word in text for word in ACTION_WORDS):
            issues.append("action_missing")
            suggestions.append("补一个读者现在能照做的小步骤。")
            score -= 10
        if paragraphs and max(len(paragraph) for paragraph in paragraphs) > 260:
            issues.append("paragraph_too_long")
            suggestions.append("拆短段落，避免移动端阅读压力。")
            score -= 8
        abstract_count = sum(text.count(word) for word in ABSTRACT_WORDS)
        if abstract_count >= 5 and not any(word in text for word in EXAMPLE_WORDS):
            issues.append("abstract_density_high")
            suggestions.append("减少抽象词堆叠，用具体动作替换。")
            score -= 8

        return SectionQualityReport(
            section_id=section.section_id,
            title=section.title,
            passed=_clamp(score) >= 75,
            score=_clamp(score),
            issue_codes=issues,
            repair_suggestions=suggestions,
            metrics={
                "paragraph_count": len(paragraphs),
                "max_paragraph_length": max(
                    (len(paragraph) for paragraph in paragraphs),
                    default=0,
                ),
                "abstract_word_count": abstract_count,
            },
        )


class FinalEditorialQualityGate:
    def check(
        self,
        *,
        title_report: EditorialQualityReport,
        outline_report: EditorialQualityReport,
        body_report: BodyQualityReport,
        claim_ledger: ClaimLedger,
        visual_report: VisualNarrativeReport | None,
        asset_results: list[dict],
        min_score: int = 75,
    ) -> FinalEditorialQualityReport:
        fact_score = 100 if claim_ledger.unresolved_high_risk_count == 0 else 45
        visual_score = visual_report.score if visual_report is not None else 80
        if asset_results:
            visual_score = int(mean([visual_score, 88]))
        dimension_scores = {
            "title": title_report.score,
            "outline": outline_report.score,
            "body": body_report.score,
            "facts": fact_score,
            "visuals": visual_score,
            "reader_experience": int(mean([title_report.score, body_report.score])),
        }
        score = _clamp(int(mean(dimension_scores.values())))
        blocking: list[str] = []
        if claim_ledger.unresolved_high_risk_count > 0:
            blocking.append("unresolved_high_risk_claims")
        if body_report.score < 55:
            blocking.append("body_quality_too_low")
        if title_report.score < 50:
            blocking.append("title_quality_too_low")
        issue_codes = _dedupe(
            [
                *title_report.issue_codes,
                *outline_report.issue_codes,
                *body_report.issue_codes,
                *(visual_report.issue_codes if visual_report else []),
                *blocking,
            ]
        )
        return FinalEditorialQualityReport(
            stage="final",
            passed=score >= min_score and not blocking,
            score=score,
            issue_codes=issue_codes,
            strengths=[
                "已完成标题、大纲、正文、事实和视觉质量汇总",
                "高风险事实已纳入 ClaimLedger",
            ],
            repair_suggestions=[] if score >= min_score else ["优先修复最低分维度后再生成版本。"],
            metrics={
                "asset_count": len(asset_results),
                "unresolved_high_risk_count": claim_ledger.unresolved_high_risk_count,
            },
            dimension_scores=dimension_scores,
            blocking_issue_codes=blocking,
        )


class RepairPolicy:
    def __init__(self, *, max_attempts: int = 2) -> None:
        self.max_attempts = max(0, max_attempts)

    def next_history_item(
        self,
        *,
        stage: str,
        reason: str,
        attempt: int,
        action: str,
        section_id: str | None = None,
        slot_id: str | None = None,
    ) -> RepairHistoryItem | None:
        if attempt > self.max_attempts:
            return None
        return RepairHistoryItem(
            stage=stage,  # type: ignore[arg-type]
            reason=reason,
            attempt=attempt,
            action=action,
            section_id=section_id,
            slot_id=slot_id,
        )


def _selected_title_candidate(title_result: TitleResult):
    for candidate in title_result.candidates:
        if candidate.id == title_result.recommended_candidate_id:
            return candidate
    return title_result.candidates[0]


def _first_paragraph(markdown: str) -> str:
    for part in re.split(r"\n{2,}", markdown):
        if part.strip().startswith("#"):
            continue
        cleaned = _strip_markdown(part).strip()
        if cleaned:
            return cleaned
    return ""


def _last_paragraph(markdown: str) -> str:
    for part in reversed(re.split(r"\n{2,}", markdown)):
        if part.strip().startswith("#"):
            continue
        cleaned = _strip_markdown(part).strip()
        if cleaned:
            return cleaned
    return ""


def _strip_markdown(value: str) -> str:
    return re.sub(r"^[#>*\-\s]+", "", value.strip(), flags=re.MULTILINE)


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result
