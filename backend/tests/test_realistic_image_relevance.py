from app.ai.schemas import AssetCandidate, SelectedAssetCandidate, VisualSlotPlan
from app.core.config import Settings
from app.services.asset_selection import AssetSelector
from app.services.images.base import ImageServiceContext
from app.services.images.orchestrator import skipped_slot_asset_result
from app.services.images.providers import SvgConceptDiagramService
from app.services.images.quality import VisionQualityGate
from app.services.images.registry import ImageServiceRegistry
from app.services.images.strategy import ImageServiceStrategy


def _context() -> ImageServiceContext:
    return ImageServiceContext(
        run_id="run_123",
        article_id="article_123",
        user_id="user_123",
        target_platform="wechat_longform",
        user_plan="free",
        entitlements={"svg"},
        quota_snapshot={},
    )


def _slot(**overrides) -> VisualSlotPlan:
    data = {
        "slot_id": "asset_slot_1",
        "section_id": "section_1",
        "target_block_id": "section_1_p1",
        "paragraph_index": 1,
        "anchor_hash": "hash_1",
        "paragraph_excerpt": "腾讯滨海大厦是深圳科技产业的真实地标，体现城市创新氛围。",
        "visual_intent": "展示腾讯滨海大厦真实建筑外观。",
        "visual_type": "real_photo",
        "placement_kind": "inline",
        "insertion_rule": "after_paragraph",
        "search_queries": ["Tencent Seafront Towers Shenzhen"],
        "generation_prompt": "腾讯滨海大厦真实建筑摄影，横向构图。",
        "negative_prompt": "svg, icon, diagram, generic office, beach",
        "alt_text": "腾讯滨海大厦真实建筑外观",
        "caption": "真实建筑照片支撑段落中的深圳科技地标表达。",
        "provider_preference": ["svg"],
        "aspect_ratio": "16:9",
        "must_include": ["腾讯滨海大厦"],
        "must_avoid": ["svg", "icon", "diagram", "generic office"],
        "match_threshold": 75,
        "priority": 1,
        "provider_constraints": {
            "image_role": "entity_photo",
            "concreteness_level": "specific_entity",
            "svg_allowed": False,
        },
    }
    data.update(overrides)
    return VisualSlotPlan(**data)


def test_real_entity_photo_slot_skips_when_only_svg_is_available() -> None:
    settings = Settings(environment="test")
    registry = ImageServiceRegistry([SvgConceptDiagramService(settings=settings)])
    decision = ImageServiceStrategy(settings=settings, registry=registry).decide(
        slot=_slot(),
        context=_context(),
    )

    assert decision.selected_provider == "skip_slot"
    assert decision.fallback_chain == []
    assert {"provider": "svg", "reason": "svg_not_allowed_for_slot"} in decision.skipped_providers


def test_diagram_slot_can_use_svg_when_svg_is_explicitly_allowed() -> None:
    settings = Settings(environment="test")
    registry = ImageServiceRegistry([SvgConceptDiagramService(settings=settings)])
    decision = ImageServiceStrategy(settings=settings, registry=registry).decide(
        slot=_slot(
            visual_type="diagram",
            visual_intent="用流程图解释文章生成工作流。",
            provider_preference=["svg"],
            must_include=[],
            must_avoid=[],
            provider_constraints={
                "image_role": "process_diagram",
                "concreteness_level": "abstract_concept",
                "svg_allowed": True,
                "svg_allowed_reason": "段落描述流程步骤，适合结构化图解。",
            },
        ),
        context=_context(),
    )

    assert decision.selected_provider == "svg"
    assert decision.fallback_chain == ["svg"]


def test_selector_rejects_high_generic_stock_risk_even_with_keyword_overlap() -> None:
    slot = _slot(
        must_include=["innovation", "office"],
        paragraph_excerpt="这段讨论创新团队在真实办公室里协作推进产品。",
        visual_intent="展示真实办公室中的创新团队协作。",
        search_queries=["innovation office team"],
        generation_prompt="real office team innovation collaboration",
        provider_constraints={"image_role": "real_scene", "svg_allowed": False},
    )
    candidate = AssetCandidate(
        candidate_id="pexels_generic_office",
        slot_id=slot.slot_id,
        provider="pexels",
        asset_type="image",
        preview_url="https://images.pexels.test/generic-office.jpg",
        source_url="https://www.pexels.com/photo/generic-office/",
        source_title="Innovation office team collaboration",
        source_alt="Innovation office team collaboration",
        width=1800,
        height=1200,
        raw_metadata={
            "query": "innovation office team",
            "generic_stock_risk": "high",
        },
    )

    assessment = AssetSelector().score_candidate(slot=slot, candidate=candidate)

    assert assessment.passed is False
    assert assessment.rejected_reason == "候选素材泛图库风险过高，不适合自动插入。"


def test_vision_gate_rejects_svg_when_slot_is_not_svg_eligible() -> None:
    slot = _slot()
    candidate = AssetCandidate(
        candidate_id="svg_asset_slot_1",
        slot_id=slot.slot_id,
        provider="svg",
        asset_type="svg",
        source_title="SVG 概念图",
        source_alt="SVG 概念图",
        raw_metadata={},
    )
    selected = SelectedAssetCandidate(
        candidate=candidate,
        assessment=AssetSelector().score_candidate(slot=slot, candidate=candidate),
    )

    result = VisionQualityGate().check(slot=slot, selected=selected)

    assert result.passed is False
    assert result.action == "skip_slot"
    assert "当前段落需要真实图片，SVG 不符合使用资格" in result.reasons


def test_skipped_slot_result_preserves_frontend_quality_evidence() -> None:
    result = skipped_slot_asset_result(
        slot=_slot(),
        reason="all_candidates_low_relevance",
        attempted_providers=["pexels", "unsplash", "openai_image"],
        failures=[{"provider": "pexels", "reason": "low_match_score"}],
        best_failed_score=42,
    )

    assert result["provider"] == "skip_slot"
    assert result["asset_type"] == "skipped"
    assert result["metadata"]["action"] == "skip_slot"
    assert result["metadata"]["skip_reason"] == "all_candidates_low_relevance"
    assert result["metadata"]["strategy"]["attempted_providers"] == [
        "pexels",
        "unsplash",
        "openai_image",
    ]
    assert result["metadata"]["quality_gate"]["vision"]["generic_stock_risk"] == "high"
    assert "已跳过以避免错图" in result["metadata"]["user_visible_message"]
