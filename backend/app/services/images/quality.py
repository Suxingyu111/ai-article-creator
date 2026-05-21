from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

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
