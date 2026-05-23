from __future__ import annotations

import re

from app.ai.schemas import (
    AssetCandidate,
    AssetMatchAssessment,
    SelectedAssetCandidate,
    VisualSlotPlan,
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]+")
_REAL_IMAGE_MIN_FINAL_SCORE = 65
_REAL_IMAGE_MIN_SEMANTIC_SCORE = 45
_ANIMAL_ENTITY_IDS = {"tiger", "lion"}
_REQUIRED_ENTITY_GROUPS = (
    ("tiger", ("老虎", "东北虎", "孟加拉虎", "tiger", "siberian tiger", "bengal tiger")),
    ("lion", ("狮子", "非洲狮", "lion", "african lion")),
    ("shenzhen_bay", ("深圳湾", "Shenzhen Bay")),
    ("tencent_towers", ("腾讯滨海大厦", "腾讯", "Tencent Seafront Towers", "Tencent")),
    ("pingan_finance_center", ("平安金融中心", "Ping An Finance Center")),
    ("colosseum", ("斗兽场", "古罗马", "罗马斗兽场", "Colosseum", "ancient Rome")),
)
_ANIMAL_OBJECT_TERMS = (
    "pendant",
    "chain",
    "figurine",
    "figure",
    "figures",
    "statue",
    "sculpture",
    "toy",
    "wood",
    "wooden",
    "carving",
    "jewelry",
    "ornament",
    "logo",
)


class AssetSelector:
    def score_candidate(
        self,
        *,
        slot: VisualSlotPlan,
        candidate: AssetCandidate,
        used_source_urls: set[str] | None = None,
    ) -> AssetMatchAssessment:
        used_source_urls = used_source_urls or set()
        candidate_text = " ".join(
            value
            for value in [
                candidate.source_title,
                candidate.source_alt,
                candidate.source_url,
                str(candidate.raw_metadata.get("photographer") or ""),
            ]
            if value
        )
        query_text = str(candidate.raw_metadata.get("query") or "")
        positive_text = " ".join(
            [
                slot.paragraph_excerpt,
                slot.visual_intent,
                slot.generation_prompt,
                " ".join(slot.search_queries),
                " ".join(slot.must_include),
            ]
        )
        negative_text = " ".join([slot.negative_prompt or "", " ".join(slot.must_avoid)])

        if candidate.provider in {
            "svg",
            "mermaid",
            "nano_banana",
            "openai_image",
            "iconify",
            "local_meme_template",
        }:
            semantic_score = 95
        else:
            semantic_score = _real_image_semantic_score(
                slot=slot,
                positive_text=positive_text,
                candidate_text=candidate_text,
                query_text=query_text,
            )
        if _contains_any(candidate_text, negative_text):
            semantic_score = max(0, semantic_score - 35)
        generic_stock_risk = str(candidate.raw_metadata.get("generic_stock_risk") or "").lower()
        generic_stock_blocked = generic_stock_risk == "high"
        if generic_stock_blocked:
            semantic_score = min(semantic_score, 35)
        visual_quality_score = _visual_quality_score(candidate)
        placement_fit_score = 90 if candidate.asset_type in {"image", "svg"} else 75
        source_reliability_score = 90 if candidate.source_url else 70
        duplication_penalty = (
            20 if candidate.source_url and candidate.source_url in used_source_urls else 0
        )
        final_score = round(
            semantic_score * 0.45
            + visual_quality_score * 0.20
            + placement_fit_score * 0.20
            + source_reliability_score * 0.10
            - duplication_penalty
        )
        final_score = max(0, min(100, final_score))
        exact_passed = final_score >= slot.match_threshold and semantic_score >= 45
        real_image_passed = (
            candidate.provider in {"pexels", "unsplash", "pixabay", "openverse", "giphy", "imgflip"}
            and candidate.asset_type == "image"
            and final_score >= _REAL_IMAGE_MIN_FINAL_SCORE
            and semantic_score >= _REAL_IMAGE_MIN_SEMANTIC_SCORE
        )
        passed = (exact_passed or real_image_passed) and not generic_stock_blocked
        return AssetMatchAssessment(
            candidate_id=candidate.candidate_id,
            slot_id=slot.slot_id,
            semantic_score=semantic_score,
            visual_quality_score=visual_quality_score,
            placement_fit_score=placement_fit_score,
            source_reliability_score=source_reliability_score,
            duplication_penalty=duplication_penalty,
            final_score=final_score,
            passed=passed,
            selected_reason=(
                _selected_reason(final_score=final_score, exact_passed=exact_passed)
                if passed
                else None
            ),
            rejected_reason=(
                None
                if passed
                else "候选素材泛图库风险过高，不适合自动插入。"
                if generic_stock_blocked
                else f"候选素材综合评分 {final_score}，低于匹配阈值。"
            ),
        )

    def select_best(
        self,
        *,
        slot: VisualSlotPlan,
        candidates: list[AssetCandidate],
        used_source_urls: set[str] | None = None,
    ) -> SelectedAssetCandidate:
        return self.rank_candidates(
            slot=slot,
            candidates=candidates,
            used_source_urls=used_source_urls,
        )[0]

    def rank_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        candidates: list[AssetCandidate],
        used_source_urls: set[str] | None = None,
    ) -> list[SelectedAssetCandidate]:
        if not candidates:
            raise ValueError("asset_no_candidates")
        ranked = [
            SelectedAssetCandidate(
                candidate=candidate,
                assessment=self.score_candidate(
                    slot=slot,
                    candidate=candidate,
                    used_source_urls=used_source_urls,
                ),
            )
            for candidate in candidates
        ]
        return sorted(ranked, key=lambda item: item.assessment.final_score, reverse=True)


def _overlap_score(expected_text: str, candidate_text: str) -> int:
    expected_tokens = _tokens(expected_text)
    candidate_tokens = _tokens(candidate_text)
    if not expected_tokens:
        return 50
    if not candidate_tokens:
        return 30
    overlap = expected_tokens & candidate_tokens
    ratio = len(overlap) / max(1, min(len(expected_tokens), 5))
    score = 35 + round(ratio * 65)
    return max(0, min(100, score))


def _tokens(text: str) -> set[str]:
    tokens = {token.lower() for token in _TOKEN_RE.findall(text)}
    for match in _HAN_RE.findall(text):
        if len(match) <= 4:
            tokens.add(match)
        for size in (2, 3, 4):
            if len(match) < size:
                continue
            tokens.update(match[index : index + size] for index in range(len(match) - size + 1))
    return tokens


def _contains_any(text: str, blocked_text: str) -> bool:
    blocked_tokens = _tokens(blocked_text)
    if not blocked_tokens:
        return False
    return bool(_tokens(text) & blocked_tokens)


def _real_image_semantic_score(
    *,
    slot: VisualSlotPlan,
    positive_text: str,
    candidate_text: str,
    query_text: str,
) -> int:
    base_score = _overlap_score(positive_text, candidate_text)
    if query_text:
        query_score = _overlap_score(positive_text, query_text)
        base_score = min(85, base_score + round(max(0, query_score - base_score) * 0.15))

    required_entity_groups = _required_entity_groups(slot)
    if required_entity_groups:
        requires_animal = any(
            entity_id in _ANIMAL_ENTITY_IDS for entity_id, _aliases in required_entity_groups
        )
        matched_count = sum(
            1
            for _entity_id, aliases in required_entity_groups
            if _contains_alias(candidate_text, aliases)
        )
        coverage = matched_count / len(required_entity_groups)
        if matched_count == 0:
            base_score = max(0, base_score - 35)
        else:
            base_score = min(100, base_score + round(coverage * 15))
            if coverage < 1:
                base_score = max(0, base_score - round((1 - coverage) * 10))
        if requires_animal and _contains_alias(candidate_text, _ANIMAL_OBJECT_TERMS):
            base_score = max(0, base_score - 30)
    else:
        must_include_tokens = _tokens(" ".join(slot.must_include))
        if must_include_tokens:
            candidate_tokens = _tokens(candidate_text)
            matched_count = len(must_include_tokens & candidate_tokens)
            coverage = matched_count / len(must_include_tokens)
            if matched_count == 0:
                base_score = max(0, base_score - 25)
            else:
                base_score = min(100, base_score + round(coverage * 12))
    return base_score


def _required_entity_groups(slot: VisualSlotPlan) -> list[tuple[str, tuple[str, ...]]]:
    explicit_text = " ".join(slot.must_include)
    if explicit_text:
        return [
            (entity_id, aliases)
            for entity_id, aliases in _REQUIRED_ENTITY_GROUPS
            if _contains_alias(explicit_text, aliases)
        ]

    inferred_text = " ".join(
        [
            slot.alt_text,
            slot.caption,
            slot.generation_prompt,
            slot.visual_intent,
            slot.paragraph_excerpt,
        ]
    )
    matched_groups = [
        (entity_id, aliases)
        for entity_id, aliases in _REQUIRED_ENTITY_GROUPS
        if _contains_alias(inferred_text, aliases)
    ]
    animal_groups = [
        group for group in matched_groups if group[0] in _ANIMAL_ENTITY_IDS
    ]
    return animal_groups or matched_groups[:3]


def _contains_alias(text: str, aliases: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(alias.lower() in lowered for alias in aliases)


def _visual_quality_score(candidate: AssetCandidate) -> int:
    if candidate.width and candidate.height:
        if candidate.width >= 1000 and candidate.height >= 600:
            return 92
        if candidate.width >= 800 and candidate.height >= 450:
            return 82
    return 72


def _selected_reason(*, final_score: int, exact_passed: bool) -> str:
    if exact_passed:
        return f"候选素材与段落意图匹配，综合评分 {final_score}。"
    return f"真实图库候选与段落关键词基本匹配，综合评分 {final_score}，优先保留真实图片。"
