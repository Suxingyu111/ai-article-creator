from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.ai.editorial_schemas import VisionQualityResult
from app.ai.schemas import SelectedAssetCandidate, VisualSlotPlan


class VisualQualityResult(BaseModel):
    passed: bool
    score: int
    reasons: list[str]
    required_entities_present: bool
    forbidden_entities_absent: bool
    license_acceptable: bool
    safety_acceptable: bool
    duplicate_risk: Literal["low", "medium", "high"]
    action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]


class VisualQualityGate:
    def check(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        used_source_urls: set[str] | None = None,
    ) -> VisualQualityResult:
        used_source_urls = used_source_urls or set()
        candidate = selected.candidate
        reasons: list[str] = []
        score = selected.assessment.final_score

        required_entities_present = _required_entities_present(slot=slot, selected=selected)
        if required_entities_present:
            reasons.append("段落核心实体匹配")
        else:
            reasons.append("缺少段落核心实体")
            score -= 20

        forbidden_entities_absent = not (
            candidate.risk_flags
            or _metadata_has_blocked_policy(candidate.raw_metadata)
            or _contains_forbidden_text(slot=slot, selected=selected)
        )
        if forbidden_entities_absent:
            reasons.append("未命中禁止元素")
        else:
            reasons.append("候选包含风险标记或禁止元素")
            score -= 25

        license_acceptable = _license_acceptable(candidate=candidate)
        if license_acceptable:
            reasons.append("授权信息可接受")
        else:
            reasons.append("授权策略不允许自动使用")
            score -= 35

        safety_acceptable = not candidate.safety_labels or all(
            label in {"safe", "g", "pg", "editorial"} for label in candidate.safety_labels
        )
        if safety_acceptable:
            reasons.append("安全标签可接受")
        else:
            reasons.append("安全标签不适合自动插入")
            score -= 30

        duplicate_risk: Literal["low", "medium", "high"] = "low"
        if candidate.source_url and candidate.source_url in used_source_urls:
            duplicate_risk = "high"
            reasons.append("来源与文章已用素材重复")
            score -= 20

        score = max(0, min(100, score))
        passed = (
            score >= max(50, slot.match_threshold - 15)
            and license_acceptable
            and safety_acceptable
            and duplicate_risk != "high"
        )
        action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]
        if passed:
            action = "accept"
        elif not license_acceptable or duplicate_risk == "high":
            action = "try_next_candidate"
        elif slot.risk_level == "high":
            action = "skip_slot"
        else:
            action = "fallback_provider"

        return VisualQualityResult(
            passed=passed,
            score=score,
            reasons=reasons,
            required_entities_present=required_entities_present,
            forbidden_entities_absent=forbidden_entities_absent,
            license_acceptable=license_acceptable,
            safety_acceptable=safety_acceptable,
            duplicate_risk=duplicate_risk,
            action=action,
        )


class VisionQualityGate:
    def check(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
    ) -> VisionQualityResult:
        if _is_svg_like(selected) and not _svg_allowed_for_slot(slot):
            return VisionQualityResult(
                passed=False,
                score=0,
                reasons=["当前段落需要真实图片，SVG 不符合使用资格"],
                required_entities_present=False,
                forbidden_entities_absent=True,
                story_role_match=False,
                watermark_or_text_risk="low",
                action="skip_slot",
            )
        if (
            slot.visual_type in {"diagram", "icon", "concept_svg", "chart"}
            or selected.candidate.provider in {"svg", "mermaid", "iconify"}
            or selected.candidate.asset_type in {"svg", "diagram", "icon"}
        ):
            return VisionQualityResult(
                passed=True,
                score=max(75, selected.assessment.final_score),
                reasons=["结构化或系统生成素材不需要额外视觉识别"],
                required_entities_present=True,
                forbidden_entities_absent=True,
                story_role_match=True,
                watermark_or_text_risk="low",
                action="accept",
            )

        score = selected.assessment.final_score
        reasons: list[str] = []
        candidate_text = _candidate_text(selected)
        required_entities_present = True
        if slot.must_include:
            required_entities_present = all(
                _entity_present(value, candidate_text) for value in slot.must_include
            )
        if required_entities_present:
            reasons.append("视觉候选包含核心实体或无需实体校验")
        else:
            reasons.append("视觉候选缺少 must_include 中的核心实体")
            score -= 30

        forbidden_entities_absent = not any(
            _entity_present(value, candidate_text) for value in slot.must_avoid
        )
        if forbidden_entities_absent:
            reasons.append("未发现 must_avoid 中的禁止元素")
        else:
            reasons.append("视觉候选疑似包含禁止元素")
            score -= 25

        story_role = str(slot.provider_constraints.get("story_role") or "")
        story_role_match = _story_role_matches(
            story_role=story_role,
            slot=slot,
            candidate_text=candidate_text,
        )
        if story_role_match:
            reasons.append("视觉内容符合叙事角色")
        else:
            reasons.append("视觉内容和叙事角色关联较弱")
            score -= 12

        watermark_or_text_risk: Literal["low", "medium", "high"] = "low"
        if any(word in candidate_text for word in ("watermark", "logo", "text overlay")):
            watermark_or_text_risk = "high"
            reasons.append("候选可能存在水印、logo 或文字遮挡")
            score -= 25

        score = max(0, min(100, score))
        passed = (
            score >= max(60, slot.match_threshold - 10)
            and required_entities_present
            and forbidden_entities_absent
            and watermark_or_text_risk != "high"
        )
        action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]
        if passed:
            action = "accept"
        elif slot.risk_level == "high":
            action = "skip_slot"
        elif not required_entities_present or not forbidden_entities_absent:
            action = "try_next_candidate"
        else:
            action = "fallback_provider"

        return VisionQualityResult(
            passed=passed,
            score=score,
            reasons=reasons,
            required_entities_present=required_entities_present,
            forbidden_entities_absent=forbidden_entities_absent,
            story_role_match=story_role_match,
            watermark_or_text_risk=watermark_or_text_risk,
            action=action,
        )


def _required_entities_present(*, slot: VisualSlotPlan, selected: SelectedAssetCandidate) -> bool:
    if not slot.must_include:
        return True
    candidate_text = " ".join(
        value
        for value in [
            selected.candidate.source_title,
            selected.candidate.source_alt,
            selected.candidate.source_url,
            str(selected.candidate.raw_metadata.get("query") or ""),
            str(selected.candidate.raw_metadata.get("tags") or ""),
        ]
        if value
    ).lower()
    return any(value.lower() in candidate_text for value in slot.must_include)


def _contains_forbidden_text(*, slot: VisualSlotPlan, selected: SelectedAssetCandidate) -> bool:
    if not slot.must_avoid:
        return False
    candidate_text = " ".join(
        value
        for value in [
            selected.candidate.source_title,
            selected.candidate.source_alt,
            str(selected.candidate.raw_metadata),
        ]
        if value
    ).lower()
    return any(value.lower() in candidate_text for value in slot.must_avoid)


def _license_acceptable(*, candidate) -> bool:
    values = {
        str(candidate.license_title or "").strip().lower(),
        str(candidate.raw_metadata.get("license") or "").strip().lower(),
        str(candidate.raw_metadata.get("license_policy") or "").strip().lower(),
    }
    blocked = {"blocked", "all-rights-reserved", "all rights reserved", "unknown_for_publish"}
    return not bool(values & blocked)


def _metadata_has_blocked_policy(metadata: dict) -> bool:
    return str(metadata.get("safety_policy") or "").lower() == "blocked"


def _candidate_text(selected: SelectedAssetCandidate) -> str:
    candidate = selected.candidate
    return " ".join(
        value
        for value in [
            candidate.source_title,
            candidate.source_alt,
            candidate.source_url,
            candidate.preview_url,
            str(candidate.raw_metadata.get("query") or ""),
            str(candidate.raw_metadata.get("tags") or ""),
            str(candidate.raw_metadata.get("description") or ""),
        ]
        if value
    ).lower()


def _is_svg_like(selected: SelectedAssetCandidate) -> bool:
    return selected.candidate.provider in {"svg", "mermaid", "iconify"} or (
        selected.candidate.asset_type in {"svg", "diagram", "icon"}
    )


def _svg_allowed_for_slot(slot: VisualSlotPlan) -> bool:
    explicit = slot.svg_allowed
    if explicit is None and "svg_allowed" in slot.provider_constraints:
        explicit = bool(slot.provider_constraints.get("svg_allowed"))
    if explicit is not None:
        return bool(explicit)

    image_role = str(slot.image_role or slot.provider_constraints.get("image_role") or "")
    concreteness = str(
        slot.concreteness_level
        or slot.provider_constraints.get("concreteness_level")
        or ""
    )
    if image_role in {"entity_photo", "real_scene", "hero_cover"}:
        return False
    if concreteness in {"specific_entity", "specific_scene"}:
        return False
    if slot.visual_type in {"diagram", "chart", "concept_svg", "icon"}:
        return True
    return slot.visual_type not in {"real_photo", "generated_image"}


def _story_role_matches(*, story_role: str, slot: VisualSlotPlan, candidate_text: str) -> bool:
    if not story_role:
        return True
    combined = f"{slot.visual_intent} {slot.paragraph_excerpt} {candidate_text}".lower()
    if story_role == "method":
        return any(
            word in combined
            for word in ("workflow", "process", "step", "task", "流程", "步骤", "任务")
        )
    if story_role == "proof":
        return bool(slot.must_include) or any(
            word in combined
            for word in ("building", "city", "data", "chart", "case", "证据", "案例")
        )
    if story_role == "scene":
        return any(
            word in combined
            for word in ("office", "workspace", "city", "home", "场景", "工作")
        )
    return True


def _entity_present(value: str, candidate_text: str) -> bool:
    normalized = value.strip().lower()
    if not normalized:
        return False
    aliases = {
        "海滩": ["beach"],
        "腾讯": ["tencent"],
        "深圳": ["shenzhen"],
        "建筑": ["building", "architecture"],
        "知识": ["knowledge"],
        "工作台": ["workspace"],
    }
    values = [normalized, *aliases.get(normalized, [])]
    return any(item in candidate_text for item in values)
