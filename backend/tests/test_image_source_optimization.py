from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.ai.schemas import (
    AssetCandidate,
    AssetMatchAssessment,
    MarkdownSemanticBlock,
    SelectedAssetCandidate,
    VisualAssetPlan,
    VisualSlotPlan,
)
from app.core.config import Settings
from app.services.asset_selection import AssetSelector
from app.services.images.base import ImageServiceContext
from app.services.images.providers import (
    GiphyMemeService,
    ImgflipMemeService,
    LocalMemeTemplateService,
    MermaidDiagramService,
    OpenAIImageGenerationService,
    OpenverseImageSearchService,
    PixabayImageSearchService,
    UnsplashImageSearchService,
)
from app.services.images.quality import VisualQualityGate
from app.services.images.registry import build_default_image_service_registry
from app.services.images.rendering import render_provider_svg
from app.services.images.strategy import ImageServiceStrategy
from app.workflows.article_creation.runner import (
    _ensure_preferred_provider_coverage,
    _fallback_visual_slot,
    _preferred_asset_providers,
)


def _slot(
    *,
    slot_id: str = "slot_1",
    visual_type: str = "real_photo",
    provider_preference: list[str] | None = None,
    tags: list[str] | None = None,
    risk_level: str = "low",
    provider_constraints: dict | None = None,
) -> VisualSlotPlan:
    return VisualSlotPlan(
        slot_id=slot_id,
        section_id="section_1",
        target_block_id="section_1_p1",
        paragraph_index=1,
        anchor_hash="anchor_1",
        paragraph_excerpt="文章段落讨论 AI 图文创作平台如何自动选择真实照片、图表和表情包。",
        visual_intent="展示 AI 图文创作平台的配图策略",
        visual_type=visual_type,
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["AI content creation workflow"],
        generation_prompt="Create a clean editorial image about AI article visual orchestration.",
        negative_prompt="watermark, unrelated",
        alt_text="AI 图文创作平台配图策略",
        caption="AI 图文创作平台配图策略示意",
        provider_preference=provider_preference or ["svg"],
        aspect_ratio="16:9",
        must_include=["AI", "workflow"],
        must_avoid=["watermark"],
        match_threshold=70,
        priority=1,
        intent_tags=tags or [],
        risk_level=risk_level,
        provider_constraints=provider_constraints or {},
    )


def _context() -> ImageServiceContext:
    return ImageServiceContext(
        run_id="run_image_optimization",
        article_id="article_image_optimization",
        user_id="user_image_optimization",
        target_platform="wechat_longform",
        user_plan="premium",
        entitlements={
            "stock_search",
            "pexels_search",
            "unsplash_search",
            "pixabay_search",
            "openverse_search",
            "ai_image_generation",
            "openai_image",
            "nano_banana",
            "mermaid",
            "iconify",
            "meme_search",
            "svg",
        },
        quota_snapshot={"stock_search": 100, "ai_image_generation": 10, "meme_search": 20},
    )


def test_configured_fallback_policy_selects_new_stock_provider() -> None:
    settings = Settings(
        environment="test",
        asset_provider_mock_mode=True,
        image_fallback_policy_config=json.dumps(
            {
                "real_photo": {
                    "chain": ["unsplash", "pixabay", "openverse", "svg"],
                    "high_risk_chain": ["openverse", "svg"],
                    "free_user_chain": ["pixabay", "svg"],
                    "premium_user_chain": ["unsplash", "pixabay", "openverse", "svg"],
                }
            }
        ),
    )
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)

    decision = strategy.decide(
        slot=_slot(visual_type="real_photo", provider_preference=["pexels"]),
        context=_context(),
    )
    high_risk_decision = strategy.decide(
        slot=_slot(
            visual_type="real_photo",
            provider_preference=["pexels"],
            risk_level="high",
        ),
        context=_context(),
    )

    assert decision.selected_provider == "unsplash"
    assert decision.fallback_chain[:3] == ["unsplash", "pixabay", "openverse"]
    assert "svg" not in decision.fallback_chain
    assert {"provider": "svg", "reason": "svg_not_allowed_for_slot"} in decision.skipped_providers
    assert high_risk_decision.fallback_chain == ["openverse"]


def test_explicit_giphy_preference_is_not_removed_by_humor_tag_guard() -> None:
    settings = Settings(environment="test", asset_provider_mock_mode=True)
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)

    decision = strategy.decide(
        slot=_slot(
            visual_type="humor_meme",
            provider_preference=["giphy", "imgflip", "bing_meme"],
            tags=["emoji"],
        ),
        context=_context(),
    )

    assert decision.selected_provider == "giphy"
    assert decision.fallback_chain[:3] == ["giphy", "imgflip", "bing_meme"]


def test_meme_provider_preference_without_humor_intent_falls_back_to_svg() -> None:
    settings = Settings(environment="test", asset_provider_mock_mode=True)
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)

    slot = _slot(
        visual_type="concept_svg",
        provider_preference=["local_meme_template", "svg"],
        tags=[],
    ).model_copy(
        update={
            "paragraph_excerpt": "资料采集的首要任务是界定什么值得存，避免仓库迅速沦为垃圾堆。",
            "visual_intent": "展示资料采集范围、价值判断和标签治理之间的关系。",
            "generation_prompt": (
                "Create a clean editorial diagram about knowledge base governance."
            ),
            "alt_text": "资料采集治理示意图",
            "caption": "资料采集治理示意图",
            "search_queries": ["knowledge base governance workflow"],
        }
    )

    decision = strategy.decide(
        slot=slot,
        context=_context(),
    )

    assert decision.selected_provider == "svg"
    assert "local_meme_template" not in decision.fallback_chain


def test_fallback_slot_does_not_mark_serious_paragraph_as_meme() -> None:
    block = MarkdownSemanticBlock(
        block_id="section_1_p1",
        section_id="section_1",
        section_title="资料采集规范",
        block_type="paragraph",
        paragraph_index=1,
        text="资料采集的首要任务是界定什么值得存，避免仓库迅速沦为垃圾堆。",
        excerpt="资料采集的首要任务是界定什么值得存，避免仓库迅速沦为垃圾堆。",
        anchor_hash="hash_section_1_p1",
        start_offset=0,
        end_offset=30,
        word_count=30,
    )

    slot = _fallback_visual_slot(
        slot_id="asset_slot_local_meme_template",
        block=block,
        selected_title="知识库图片治理",
        preferred_provider="local_meme_template",
    )

    assert slot.visual_type == "concept_svg"
    assert "humor" not in slot.intent_tags
    assert "meme" not in slot.intent_tags
    assert "meme" in slot.must_avoid


def test_fallback_real_photo_slot_marks_svg_as_not_allowed() -> None:
    block = MarkdownSemanticBlock(
        block_id="section_1_p1",
        section_id="section_1",
        section_title="深圳科技地标",
        block_type="paragraph",
        paragraph_index=1,
        text="腾讯滨海大厦的连廊和玻璃幕墙展示深圳科技建筑气质。",
        excerpt="腾讯滨海大厦的连廊和玻璃幕墙展示深圳科技建筑气质。",
        anchor_hash="hash_section_1_p1",
        start_offset=0,
        end_offset=30,
        word_count=30,
    )

    slot = _fallback_visual_slot(
        slot_id="asset_slot_pexels",
        block=block,
        selected_title="深圳科技地标",
        preferred_provider="pexels",
    )

    assert slot.visual_type == "real_photo"
    assert slot.provider_preference == ["pexels"]
    assert slot.provider_constraints["image_role"] == "real_scene"
    assert slot.provider_constraints["svg_allowed"] is False
    assert slot.svg_allowed is False


def test_missing_visual_preference_defaults_to_real_image_sources() -> None:
    providers = _preferred_asset_providers(SimpleNamespace(input_json={}))

    assert providers[:3] == ["pexels", "openverse", "pixabay"]
    assert providers[-1] == "svg"


def test_provider_svg_wraps_long_chinese_copy() -> None:
    slot = _slot(
        visual_type="concept_svg",
        provider_preference=["svg"],
    ).model_copy(
        update={
            "caption": (
                "这张图对应本段关于资料采集的首要任务是界定什么值得存"
                "否则仓库会迅速沦为垃圾堆"
            ),
            "visual_intent": (
                "围绕段落内容配图：资料采集的首要任务是界定什么值得存，"
                "否则仓库会迅速沦为垃圾堆，并通过分类标签保证复用。"
            ),
            "paragraph_excerpt": (
                "资料采集的首要任务是界定什么值得存，否则仓库会迅速沦为垃圾堆。"
                "我们建议用行动关联度倒推采集范围。"
            ),
        }
    )

    svg = render_provider_svg(
        provider="svg",
        slot=slot,
        label="受控概念图",
        variant="concept",
    ).decode("utf-8")

    assert "<tspan" in svg
    assert (
        "这张图对应本段关于资料采集的首要任务是界定什么值得存"
        "否则仓库会迅速沦为垃圾堆</text>"
        not in svg
    )


@pytest.mark.asyncio
async def test_new_provider_services_generate_mock_auditable_payloads(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        asset_provider_mock_mode=True,
        local_meme_template_dir=str(tmp_path),
    )
    providers = [
        UnsplashImageSearchService(settings=settings),
        PixabayImageSearchService(settings=settings),
        OpenverseImageSearchService(settings=settings),
        OpenAIImageGenerationService(settings=settings),
        LocalMemeTemplateService(settings=settings),
        ImgflipMemeService(settings=settings),
        GiphyMemeService(settings=settings),
    ]
    context = _context()

    payloads = []
    for service in providers:
        meme_providers = {"local_meme_template", "imgflip", "giphy"}
        visual_type = "humor_meme" if service.provider in meme_providers else "real_photo"
        if service.provider == "openai_image":
            visual_type = "generated_image"
        slot = _slot(
            slot_id=service.provider,
            visual_type=visual_type,
            provider_preference=[service.provider],
            tags=["humor", "meme"] if visual_type == "humor_meme" else [],
        )
        candidates = await service.collect_candidates(slot=slot, context=context)
        selected = _selected(candidates[0])
        payload = await service.generate_payload(slot=slot, selected=selected, context=context)
        payloads.append(payload)

        assert payload.provider == service.provider
        assert payload.content
        assert "visual_intent" in payload.metadata
        assert "attribution" in payload.metadata
        assert "license_policy" in payload.metadata["attribution"]

    assert {payload.provider for payload in payloads} == {
        "unsplash",
        "pixabay",
        "openverse",
        "openai_image",
        "local_meme_template",
        "imgflip",
        "giphy",
    }


@pytest.mark.asyncio
async def test_unsplash_search_tracks_download_and_preserves_attribution() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.path == "/search/photos":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "unsplash_1",
                            "description": "AI workflow desk",
                            "alt_description": "AI workflow desk",
                            "urls": {
                                "regular": "https://images.unsplash.test/photo.jpg?ixid=abc",
                                "raw": "https://images.unsplash.test/photo.jpg?ixid=abc",
                            },
                            "links": {
                                "html": "https://unsplash.com/photos/unsplash_1",
                                "download_location": "https://api.unsplash.com/photos/unsplash_1/download",
                            },
                            "user": {
                                "name": "Unsplash Tester",
                                "links": {"html": "https://unsplash.com/@tester"},
                            },
                            "width": 1600,
                            "height": 900,
                            "color": "#334455",
                            "blur_hash": "LKO2?U%2Tw=w]~RBVZRi};RPxuwH",
                        }
                    ]
                },
            )
        if request.url.path == "/photos/unsplash_1/download":
            return httpx.Response(
                200,
                json={"url": "https://images.unsplash.test/photo.jpg?ixid=abc"},
            )
        if request.url.host == "images.unsplash.test":
            return httpx.Response(
                200,
                content=b"image-bytes",
                headers={"content-type": "image/jpeg"},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = UnsplashImageSearchService(
            settings=Settings(
                environment="test",
                asset_provider_mock_mode=False,
                unsplash_access_key="test-key",
            ),
            http_client=client,
        )
        slot = _slot(visual_type="real_photo", provider_preference=["unsplash"])
        candidates = await service.collect_candidates(slot=slot, context=_context())
        payload = await service.generate_payload(
            slot=slot,
            selected=_selected(candidates[0]),
            context=_context(),
        )

    assert payload.provider == "unsplash"
    assert payload.content_type == "image/jpeg"
    assert payload.author_name == "Unsplash Tester"
    assert payload.metadata["attribution"]["attribution_required"] is True
    assert payload.metadata["unsplash_download_tracked"] is True
    assert any("/photos/unsplash_1/download" in url for url in requests)
    assert "ixid=abc" in str(payload.metadata["image_source_url"])


@pytest.mark.asyncio
async def test_mermaid_renders_requested_png_format(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        output_path = Path(args[args.index("-o") + 1])
        output_path.write_bytes(b"png-bytes")
        return subprocess.CompletedProcess(args=args, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    service = MermaidDiagramService(
        settings=Settings(
            environment="test",
            asset_provider_mock_mode=False,
            mermaid_cli_path="mmdc",
        )
    )
    slot = _slot(
        visual_type="diagram",
        provider_preference=["mermaid"],
        provider_constraints={"render_options": {"output_format": "png", "theme": "neutral"}},
    )
    payload = await service.generate_payload(
        slot=slot,
        selected=_selected(
            AssetCandidate(
                candidate_id="mermaid_slot",
                slot_id=slot.slot_id,
                provider="mermaid",
                asset_type="diagram",
            )
        ),
        context=_context(),
    )

    assert payload.extension == ".png"
    assert payload.content_type == "image/png"
    assert payload.metadata["render_options"]["output_format"] == "png"
    assert calls[0][calls[0].index("-o") + 1].endswith(".png")


@pytest.mark.asyncio
async def test_mermaid_mock_mode_respects_requested_png_format() -> None:
    service = MermaidDiagramService(
        settings=Settings(
            environment="test",
            asset_provider_mock_mode=True,
            mermaid_default_output_format="png",
        )
    )
    slot = _slot(visual_type="diagram", provider_preference=["mermaid"])
    payload = await service.generate_payload(
        slot=slot,
        selected=_selected(
            AssetCandidate(
                candidate_id="mermaid_slot",
                slot_id=slot.slot_id,
                provider="mermaid",
                asset_type="diagram",
            )
        ),
        context=_context(),
    )

    assert payload.extension == ".png"
    assert payload.content_type == "image/png"
    assert payload.content.startswith(b"\x89PNG")
    assert payload.metadata["render_options"]["output_format"] == "png"


@pytest.mark.asyncio
async def test_iconify_candidate_passes_default_threshold() -> None:
    settings = Settings(environment="test", asset_provider_mock_mode=True)
    service = build_default_image_service_registry(settings=settings).get("iconify")
    slot = _slot(
        visual_type="icon",
        provider_preference=["iconify"],
        tags=["list", "key_points"],
    )
    candidates = await service.collect_candidates(slot=slot, context=_context())

    selected = AssetSelector().select_best(slot=slot, candidates=candidates)

    assert selected.assessment.passed is True
    assert selected.assessment.final_score >= slot.match_threshold


@pytest.mark.asyncio
async def test_local_meme_template_candidate_passes_default_threshold(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        asset_provider_mock_mode=True,
        local_meme_template_dir=str(tmp_path),
    )
    service = build_default_image_service_registry(settings=settings).get("local_meme_template")
    slot = _slot(
        visual_type="humor_meme",
        provider_preference=["local_meme_template"],
        tags=["humor", "meme"],
    )
    candidates = await service.collect_candidates(slot=slot, context=_context())

    selected = AssetSelector().select_best(slot=slot, candidates=candidates)

    assert selected.assessment.passed is True
    assert selected.assessment.final_score >= slot.match_threshold


def test_visual_quality_gate_rejects_blocked_license_and_duplicate() -> None:
    gate = VisualQualityGate()
    slot = _slot(visual_type="real_photo", provider_preference=["openverse"])
    selected = _selected(
        AssetCandidate(
            candidate_id="openverse_bad_license",
            slot_id=slot.slot_id,
            provider="openverse",
            asset_type="image",
            source_url="https://example.com/source",
            license_title="all-rights-reserved",
            raw_metadata={"license_policy": "blocked"},
        ),
        final_score=88,
    )

    result = gate.check(slot=slot, selected=selected, used_source_urls={"https://example.com/source"})

    assert result.passed is False
    assert result.action == "try_next_candidate"
    assert result.license_acceptable is False
    assert result.duplicate_risk == "high"


def test_asset_plan_enforces_selected_provider_coverage() -> None:
    preferred = ["pexels", "unsplash", "pixabay"]
    plan = VisualAssetPlan(
        slots=[
            _slot(slot_id="ai_slot_1", provider_preference=["pexels"]),
            _slot(slot_id="ai_slot_2", provider_preference=["mermaid"]),
            _slot(slot_id="ai_slot_3", provider_preference=["pexels"]),
        ]
    )
    fallback_slots = [
        _slot(slot_id=f"fallback_{provider}", provider_preference=[provider])
        for provider in preferred
    ]

    result = _ensure_preferred_provider_coverage(
        plan=plan,
        fallback_slots=fallback_slots,
        preferred_providers=preferred,
        max_slots=3,
    )

    primary_providers = [slot.provider_preference[0] for slot in result.slots]
    assert len(result.slots) == 3
    assert set(primary_providers) == {"pexels", "unsplash", "pixabay"}


def _selected(candidate: AssetCandidate, *, final_score: int = 90) -> SelectedAssetCandidate:
    return SelectedAssetCandidate(
        candidate=candidate,
        assessment=AssetMatchAssessment(
            candidate_id=candidate.candidate_id,
            slot_id=candidate.slot_id,
            semantic_score=final_score,
            visual_quality_score=final_score,
            placement_fit_score=final_score,
            source_reliability_score=final_score,
            duplication_penalty=0,
            final_score=final_score,
            passed=True,
            selected_reason="测试候选通过。",
        ),
    )
