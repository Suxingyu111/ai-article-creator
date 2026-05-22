from __future__ import annotations

from statistics import mean

from app.ai.editorial_schemas import (
    EditorialBrief,
    ReaderJourneyPlan,
    VisualNarrativeReport,
    VisualSlotNarrativeReport,
)
from app.ai.schemas import MarkdownSemanticBlock, VisualAssetPlan, VisualSlotPlan

GENERIC_QUERIES = {"office work", "business meeting", "workspace", "laptop", "city night"}
GENERIC_CAPTIONS = ("相关配图", "一张相关配图", "配图", "示意图")


class VisualNarrativePlanner:
    def enrich_plan(
        self,
        *,
        plan: VisualAssetPlan,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
        semantic_blocks: list[MarkdownSemanticBlock],
    ) -> VisualAssetPlan:
        block_by_id = {block.block_id: block for block in semantic_blocks}
        enriched_slots = [
            self._enrich_slot(slot=slot, brief=brief, block=block_by_id.get(slot.target_block_id))
            for slot in plan.slots
        ]
        return plan.model_copy(update={"slots": enriched_slots})

    def _enrich_slot(
        self,
        *,
        slot: VisualSlotPlan,
        brief: EditorialBrief,
        block: MarkdownSemanticBlock | None,
    ) -> VisualSlotPlan:
        story_role = _story_role_for(slot=slot, block=block)
        constraints = {
            **slot.provider_constraints,
            "story_role": story_role,
            "reader_effect": _reader_effect_for(story_role),
            "caption_strategy": "explain_relation_to_paragraph",
            "avoid_generic_stock": True,
            "vision_check_required": _vision_required(slot=slot, story_role=story_role),
            "editorial_prompt_version": "v1",
            "topic": brief.topic,
        }
        caption = slot.caption
        if caption.strip() in GENERIC_CAPTIONS and block is not None:
            caption = f"这张图帮助理解本段关于“{block.excerpt[:36]}”的具体动作。"
        return slot.model_copy(update={"provider_constraints": constraints, "caption": caption})


class VisualNarrativeGate:
    def check(
        self,
        *,
        plan: VisualAssetPlan,
        semantic_blocks: list[MarkdownSemanticBlock],
    ) -> VisualNarrativeReport:
        block_by_id = {block.block_id: block for block in semantic_blocks}
        reports = [
            _check_slot(slot=slot, block=block_by_id.get(slot.target_block_id))
            for slot in plan.slots
        ]
        score = int(mean([report.score for report in reports])) if reports else 100
        issues: list[str] = []
        suggestions: list[str] = []
        for report in reports:
            issues.extend(report.issue_codes)
            suggestions.extend(report.repair_suggestions)
        if len(plan.slots) > max(1, len({block.section_id for block in semantic_blocks}) + 2):
            issues.append("image_density_high")
            suggestions.append("减少低价值配图，保留承担场景、方法或解释功能的图片。")
            score -= 8
        issues = _dedupe(issues)
        return VisualNarrativeReport(
            stage="visual_plan",
            passed=score >= 75 and all(report.passed for report in reports),
            score=max(0, min(100, score)),
            issue_codes=issues,
            strengths=["配图方案已绑定正文段落"],
            repair_suggestions=_dedupe(suggestions),
            metrics={"slot_count": len(plan.slots)},
            slot_reports=reports,
        )


def _check_slot(
    *,
    slot: VisualSlotPlan,
    block: MarkdownSemanticBlock | None,
) -> VisualSlotNarrativeReport:
    score = 90
    issues: list[str] = []
    suggestions: list[str] = []
    constraints = slot.provider_constraints
    story_role = str(constraints.get("story_role") or _story_role_for(slot=slot, block=block))

    if block is None:
        issues.append("anchor_missing")
        suggestions.append("把配图槽位重映射到存在的正文段落。")
        score -= 35
    elif slot.anchor_hash != block.anchor_hash:
        issues.append("anchor_hash_mismatch")
        suggestions.append("使用最新语义段落锚点重新生成配图计划。")
        score -= 18
    query_text = " ".join(slot.search_queries).strip().lower()
    if query_text in GENERIC_QUERIES or slot.visual_intent.strip() in GENERIC_CAPTIONS:
        issues.append("generic_stock_risk")
        suggestions.append("搜索词加入具体实体、动作或场景，避免通用图库感。")
        score -= 24
    caption = slot.caption.strip()
    if not caption or any(caption.startswith(value) for value in GENERIC_CAPTIONS):
        issues.append("caption_relation_missing")
        suggestions.append("caption 需要解释图片和正文段落之间的关系。")
        score -= 18
    if story_role not in {"scene", "contrast", "proof", "method", "emotion", "summary"}:
        issues.append("story_role_missing")
        suggestions.append("为图片指定 scene、method、proof 等叙事角色。")
        score -= 10

    score = max(0, min(100, score))
    return VisualSlotNarrativeReport(
        slot_id=slot.slot_id,
        passed=score >= 75,
        score=score,
        story_role=story_role,
        issue_codes=issues,
        repair_suggestions=suggestions,
    )


def _story_role_for(
    *,
    slot: VisualSlotPlan,
    block: MarkdownSemanticBlock | None,
) -> str:
    text = f"{slot.visual_intent} {slot.paragraph_excerpt} {block.text if block else ''}"
    if any(word in text for word in ("流程", "步骤", "闭环", "任务", "清单", "方法", "行动")):
        return "method"
    if any(word in text for word in ("数据", "证据", "对比", "事实", "案例")):
        return "proof"
    if slot.placement_kind == "hero":
        return "scene"
    if slot.visual_type in {"diagram", "chart", "concept_svg"}:
        return "method"
    return "scene"


def _reader_effect_for(story_role: str) -> str:
    return {
        "scene": "让读者迅速代入真实场景",
        "contrast": "帮助读者看见前后差异",
        "proof": "增强段落判断的可信度",
        "method": "降低步骤理解成本",
        "emotion": "补充文字难以表达的情绪",
        "summary": "帮助读者复盘全文层次",
    }.get(story_role, "提升段落理解效率")


def _vision_required(*, slot: VisualSlotPlan, story_role: str) -> bool:
    if slot.risk_level == "high":
        return True
    if slot.must_include:
        return True
    if slot.visual_type in {"real_photo", "generated_image"}:
        return True
    return story_role in {"proof", "scene"}


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result
