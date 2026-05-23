from pathlib import Path

import httpx
import pytest

from app.ai.schemas import (
    AssetCandidate,
    AssetPlacementResult,
    BodyResult,
    BodySection,
    VisualAssetPlan,
    VisualSlotPlan,
)
from app.core.config import Settings
from app.services.article_composer import ArticleComposer
from app.services.asset_generation import AssetGenerator
from app.services.asset_selection import AssetSelector
from app.services.markdown_semantics import MarkdownSemanticParser
from app.workflows.article_creation.runner import _normalize_visual_asset_plan


def test_markdown_semantic_parser_creates_stable_paragraph_blocks() -> None:
    body = BodyResult(
        sections=[
            BodySection(
                section_id="section_1",
                title="深圳科技建筑",
                markdown=(
                    "## 深圳科技建筑\n\n"
                    "腾讯滨海大厦通过连桥和开放空间，把办公、交流和城市界面连接起来。\n\n"
                    "这种建筑语言让读者直观看到深圳科技产业的创新氛围。\n"
                ),
                word_count=64,
            )
        ],
        full_markdown=(
            "# 深圳科技创新地标\n\n"
            "## 深圳科技建筑\n\n"
            "腾讯滨海大厦通过连桥和开放空间，把办公、交流和城市界面连接起来。\n\n"
            "这种建筑语言让读者直观看到深圳科技产业的创新氛围。"
        ),
    )

    blocks = MarkdownSemanticParser().parse_body(body)

    paragraph_blocks = [block for block in blocks if block.block_type == "paragraph"]
    assert [block.block_id for block in paragraph_blocks] == ["section_1_p1", "section_1_p2"]
    assert paragraph_blocks[0].section_id == "section_1"
    assert paragraph_blocks[0].paragraph_index == 1
    assert "腾讯滨海大厦" in paragraph_blocks[0].excerpt
    assert paragraph_blocks[0].anchor_hash
    assert MarkdownSemanticParser().parse_body(body)[0].anchor_hash == blocks[0].anchor_hash


def test_article_composer_inserts_image_after_target_paragraph_not_top_or_tail() -> None:
    markdown = (
        "# 深圳科技创新地标\n\n"
        "## 深圳科技建筑\n\n"
        "腾讯滨海大厦通过连桥和开放空间，把办公、交流和城市界面连接起来。\n\n"
        "这种建筑语言让读者直观看到深圳科技产业的创新氛围。\n\n"
        "## 深圳湾公园\n\n"
        "海滨栈道让城市和自然形成柔和过渡。"
    )
    body = BodyResult(
        sections=[
            BodySection(
                section_id="section_1",
                title="深圳科技建筑",
                markdown=(
                    "## 深圳科技建筑\n\n"
                    "腾讯滨海大厦通过连桥和开放空间，把办公、交流和城市界面连接起来。\n\n"
                    "这种建筑语言让读者直观看到深圳科技产业的创新氛围。"
                ),
                word_count=64,
            ),
            BodySection(
                section_id="section_2",
                title="深圳湾公园",
                markdown="## 深圳湾公园\n\n海滨栈道让城市和自然形成柔和过渡。",
                word_count=24,
            ),
        ],
        full_markdown=markdown,
    )
    blocks = MarkdownSemanticParser().parse_body(body)
    target = next(block for block in blocks if block.block_id == "section_1_p1")

    composed = ArticleComposer().compose(
        markdown=markdown,
        blocks=blocks,
        placements=[
            AssetPlacementResult(
                slot_id="asset_slot_1",
                asset_id="asset_123",
                section_id="section_1",
                target_block_id=target.block_id,
                paragraph_index=target.paragraph_index or 1,
                anchor_hash=target.anchor_hash,
                insert_after_block_id=target.block_id,
                markdown=(
                    "![深圳现代科技建筑外观](/generated-assets/run_123/asset_slot_1.jpg)\n\n"
                    "*现代建筑强化了本段关于深圳科技创新氛围的表达。*"
                ),
                placement_reason="段落讨论深圳科技建筑，图片应跟随该段解释。",
                match_score=88,
            )
        ],
    )

    assert not composed.content_markdown.lstrip().startswith("![")
    assert "## 配图建议" not in composed.content_markdown
    target_index = composed.content_markdown.index("腾讯滨海大厦通过连桥")
    image_index = composed.content_markdown.index("![深圳现代科技建筑外观]")
    next_section_index = composed.content_markdown.index("## 深圳湾公园")
    assert target_index < image_index < next_section_index
    image_blocks = [block for block in composed.content_json["blocks"] if block["type"] == "image"]
    assert image_blocks[0]["after_block_id"] == "section_1_p1"
    assert image_blocks[0]["match_score"] == 88


def test_visual_asset_plan_normalization_does_not_add_svg_for_real_entity_photo() -> None:
    slot = VisualSlotPlan(
        slot_id="img_tencent",
        section_id="section_1",
        target_block_id="section_1_p1",
        paragraph_index=1,
        anchor_hash="anchor_1",
        paragraph_excerpt="腾讯滨海大厦的连廊和玻璃幕墙展示深圳科技建筑气质。",
        visual_intent="展示腾讯滨海大厦建筑外观。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["腾讯滨海大厦 外观 连廊"],
        generation_prompt="腾讯滨海大厦外观，玻璃幕墙，连廊。",
        alt_text="腾讯滨海大厦外观",
        caption="腾讯滨海大厦的科技建筑气质",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=["腾讯滨海大厦", "连廊"],
        must_avoid=["人物特写"],
        match_threshold=75,
        priority=1,
        provider_constraints={
            "image_role": "entity_photo",
            "concreteness_level": "specific_entity",
            "svg_allowed": False,
        },
    )

    normalized = _normalize_visual_asset_plan(VisualAssetPlan(slots=[slot]))

    assert normalized.slots[0].provider_preference == ["pexels"]


def test_visual_asset_plan_normalization_keeps_svg_for_diagram_slots() -> None:
    slot = VisualSlotPlan(
        slot_id="img_workflow",
        section_id="section_1",
        target_block_id="section_1_p1",
        paragraph_index=1,
        anchor_hash="anchor_1",
        paragraph_excerpt="文章生成流程包括选题、标题、大纲、正文和配图复核。",
        visual_intent="用流程图展示文章生成工作流。",
        visual_type="diagram",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["article generation workflow"],
        generation_prompt="文章生成流程图。",
        alt_text="文章生成流程图",
        caption="文章生成工作流",
        provider_preference=["mermaid"],
        aspect_ratio="16:9",
        must_include=[],
        must_avoid=[],
        match_threshold=75,
        priority=1,
        provider_constraints={
            "image_role": "process_diagram",
            "concreteness_level": "abstract_concept",
            "svg_allowed": True,
        },
    )

    normalized = _normalize_visual_asset_plan(VisualAssetPlan(slots=[slot]))

    assert normalized.slots[0].provider_preference == ["mermaid", "svg"]


@pytest.mark.asyncio
async def test_pexels_candidate_pool_selects_candidate_related_to_paragraph(
    tmp_path: Path,
) -> None:
    seen_search_queries: list[httpx.QueryParams] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.pexels.test":
            seen_search_queries.append(request.url.params)
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 1,
                            "url": "https://www.pexels.com/photo/beach-1/",
                            "photographer": "Beach Photographer",
                            "photographer_url": "https://www.pexels.com/@beach",
                            "width": 1200,
                            "height": 800,
                            "avg_color": "#88aadd",
                            "src": {
                                "large": "https://images.pexels.test/beach.jpg",
                            },
                            "alt": "A quiet beach during sunset",
                        },
                        {
                            "id": 2,
                            "url": "https://www.pexels.com/photo/shenzhen-building-2/",
                            "photographer": "City Photographer",
                            "photographer_url": "https://www.pexels.com/@city",
                            "width": 1600,
                            "height": 900,
                            "avg_color": "#334455",
                            "src": {
                                "large": "https://images.pexels.test/shenzhen-building.jpg",
                            },
                            "alt": "Modern technology office building in Shenzhen skyline",
                        },
                    ]
                },
            )
        if request.url.host == "images.pexels.test":
            return httpx.Response(
                200,
                content=b"image-bytes",
                headers={"content-type": "image/jpeg"},
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    slot = VisualSlotPlan(
        slot_id="asset_slot_1",
        section_id="section_1",
        target_block_id="section_1_p1",
        paragraph_index=1,
        anchor_hash="hash123",
        paragraph_excerpt="腾讯滨海大厦是深圳科技创新地标，展现现代建筑和城市创新氛围。",
        visual_intent="展示深圳科技建筑与城市创新氛围",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["Shenzhen technology architecture skyline"],
        generation_prompt="深圳现代科技建筑外观，横向摄影",
        negative_prompt="beach, sunset, unrelated nature",
        alt_text="深圳现代科技建筑外观",
        caption="现代建筑强化了段落中关于深圳科技创新氛围的表达。",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=["Shenzhen", "building"],
        must_avoid=["beach"],
        match_threshold=70,
        priority=1,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = AssetGenerator(
            settings=Settings(
                environment="test",
                pexels_api_key="pexels_test_key",
                pexels_api_base_url="https://api.pexels.test",
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
            http_client=client,
        )
        candidates = await generator.collect_candidates(slot=slot)
        selected = AssetSelector().select_best(slot=slot, candidates=candidates)
        generated = await generator.persist_selected(
            run_id="run_123",
            slot=slot,
            selected=selected,
        )

    assert seen_search_queries[0]["per_page"] == "12"
    assert len(candidates) == 2
    assert selected.candidate.source_url == "https://www.pexels.com/photo/shenzhen-building-2/"
    assert selected.assessment.final_score >= slot.match_threshold
    assert generated.provider == "pexels"
    assert generated.metadata["match_score"] == selected.assessment.final_score
    assert (tmp_path / "run_123" / "asset_slot_1.jpg").read_bytes() == b"image-bytes"


@pytest.mark.asyncio
async def test_pexels_candidate_collection_uses_later_and_simplified_photo_queries(
    tmp_path: Path,
) -> None:
    seen_queries: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.pexels.test":
            query = request.url.params["query"]
            seen_queries.append(query)
            if query in {"ancient Roman Colosseum lion tiger fight", "tiger lion"}:
                return httpx.Response(
                    200,
                    json={
                        "photos": [
                            {
                                "id": 11,
                                "url": "https://www.pexels.com/photo/tiger-lion-11/",
                                "photographer": "Wildlife Photographer",
                                "photographer_url": "https://www.pexels.com/@wildlife",
                                "width": 1800,
                                "height": 1200,
                                "avg_color": "#836953",
                                "src": {
                                    "large": "https://images.pexels.test/tiger-lion.jpg",
                                },
                                "alt": "Tiger and lion in a wildlife scene",
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"photos": []})
        raise AssertionError(f"Unexpected request: {request.url}")

    slot = VisualSlotPlan(
        slot_id="asset_slot_animals",
        section_id="section_animals",
        target_block_id="section_animals_p1",
        paragraph_index=1,
        anchor_hash="hash_animals",
        paragraph_excerpt="古罗马斗兽场中老虎与狮子的直接对决，老虎胜率更高。",
        visual_intent="展示老虎与狮子的真实对峙场景。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[
            "ancient Roman Colosseum lion tiger fight",
            "tiger lion size comparison chart",
            "tiger lion",
        ],
        generation_prompt="老虎与狮子真实照片。",
        negative_prompt="cartoon, icon, svg, diagram, chart, text, watermark",
        alt_text="老虎与狮子对峙",
        caption="老虎与狮子的真实对峙场景。",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=["tiger", "lion"],
        must_avoid=["chart", "diagram", "text"],
        match_threshold=75,
        priority=1,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = AssetGenerator(
            settings=Settings(
                environment="test",
                pexels_api_key="pexels_test_key",
                pexels_api_base_url="https://api.pexels.test",
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
            http_client=client,
        )
        candidates = await generator.collect_candidates(slot=slot)

    assert "tiger lion" in seen_queries
    assert len(seen_queries) > 2
    assert candidates[0].source_alt == "Tiger and lion in a wildlife scene"


@pytest.mark.asyncio
async def test_pexels_persistence_tries_next_real_candidate_when_download_fails(
    tmp_path: Path,
) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.pexels.test":
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 11,
                            "url": "https://www.pexels.com/photo/tiger-fails-11/",
                            "photographer": "Wildlife One",
                            "photographer_url": "https://www.pexels.com/@wildlife-one",
                            "width": 1800,
                            "height": 1200,
                            "src": {
                                "large": "https://images.pexels.test/tiger-fails.jpg",
                            },
                            "alt": "Bengal tiger in a wildlife scene",
                        },
                        {
                            "id": 12,
                            "url": "https://www.pexels.com/photo/lion-works-12/",
                            "photographer": "Wildlife Two",
                            "photographer_url": "https://www.pexels.com/@wildlife-two",
                            "width": 1800,
                            "height": 1200,
                            "src": {
                                "large": "https://images.pexels.test/lion-works.jpg",
                            },
                            "alt": "Majestic lion in a wildlife scene",
                        },
                    ]
                },
            )
        if request.url.host == "images.pexels.test":
            if request.url.path.endswith("tiger-fails.jpg"):
                return httpx.Response(503, text="temporary image failure")
            return httpx.Response(
                200,
                content=b"fallback-image-bytes",
                headers={"content-type": "image/jpeg"},
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    slot = VisualSlotPlan(
        slot_id="asset_slot_animals",
        section_id="section_animals",
        target_block_id="section_animals_p1",
        paragraph_index=1,
        anchor_hash="hash_animals",
        paragraph_excerpt="老虎与狮子的直接对决中，老虎通常拥有体型优势。",
        visual_intent="展示老虎和狮子的真实野生动物照片。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["tiger lion wildlife"],
        generation_prompt="老虎与狮子真实照片。",
        negative_prompt="cartoon, icon, svg, diagram, chart, text, watermark",
        alt_text="老虎与狮子",
        caption="老虎与狮子的真实照片。",
        provider_preference=["pexels", "svg"],
        aspect_ratio="16:9",
        must_include=["tiger", "lion"],
        must_avoid=["chart", "diagram"],
        match_threshold=70,
        priority=1,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = AssetGenerator(
            settings=Settings(
                environment="test",
                pexels_api_key="pexels_test_key",
                pexels_api_base_url="https://api.pexels.test",
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
            http_client=client,
        )
        candidates = await generator.collect_candidates(slot=slot)
        ranked = AssetSelector().rank_candidates(slot=slot, candidates=candidates)
        generated, selected, errors = await generator.persist_first_available(
            run_id="run_123",
            slot=slot,
            ranked_candidates=ranked,
        )

    assert selected.candidate.source_url == "https://www.pexels.com/photo/lion-works-12/"
    assert generated.provider == "pexels"
    assert generated.metadata["selected_candidate_id"] == selected.candidate.candidate_id
    assert generated.metadata["persistence_fallback_errors"]
    assert errors
    assert (tmp_path / "run_123" / "asset_slot_animals.jpg").read_bytes() == (
        b"fallback-image-bytes"
    )


def test_pexels_selector_accepts_real_photo_with_chinese_semantic_overlap() -> None:
    slot = VisualSlotPlan(
        slot_id="asset_slot_animals",
        section_id="section_animals",
        target_block_id="section_animals_p1",
        paragraph_index=1,
        anchor_hash="hash_animals",
        paragraph_excerpt="老虎与狮子的直接对决中，老虎通常拥有体型和前肢力量优势。",
        visual_intent="展示老虎和狮子在真实野生动物场景中的对峙。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["tiger lion wildlife"],
        generation_prompt="老虎与狮子真实照片。",
        negative_prompt="cartoon, icon, svg, diagram, chart, text, watermark",
        alt_text="老虎与狮子对峙",
        caption="老虎与狮子的体型和力量对比。",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=["老虎", "狮子", "tiger", "lion"],
        must_avoid=["chart", "diagram", "text"],
        match_threshold=75,
        priority=1,
    )
    candidate = AssetCandidate(
        candidate_id="pexels_11",
        slot_id=slot.slot_id,
        provider="pexels",
        asset_type="image",
        preview_url="https://images.pexels.test/tiger-lion.jpg",
        source_url="https://www.pexels.com/photo/tiger-lion-11/",
        source_title="老虎和狮子在野生动物保护区对峙",
        source_alt="老虎和狮子在野生动物保护区对峙",
        width=1800,
        height=1200,
        raw_metadata={"query": "tiger lion wildlife"},
    )

    assessment = AssetSelector().score_candidate(slot=slot, candidate=candidate)

    assert assessment.semantic_score >= 60
    assert assessment.final_score >= 70
    assert assessment.passed is True


def test_pexels_selector_prioritizes_required_entities_inferred_from_paragraph() -> None:
    slot = VisualSlotPlan(
        slot_id="asset_slot_animals",
        section_id="section_animals",
        target_block_id="section_animals_p1",
        paragraph_index=1,
        anchor_hash="hash_animals",
        paragraph_excerpt="古罗马斗兽场记录里，老虎和狮子的直接对决经常被拿来比较胜率。",
        visual_intent="展示老虎和狮子的真实对峙，不要只展示斗兽场建筑。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[
            "Roman Colosseum lion tiger fight",
            "tiger lion wildlife",
        ],
        generation_prompt="老虎与狮子真实野生动物照片。",
        negative_prompt="cartoon, icon, svg, diagram, chart, text, watermark",
        alt_text="老虎与狮子对峙",
        caption="老虎和狮子的真实对峙场景。",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=[],
        must_avoid=["chart", "diagram", "text"],
        match_threshold=75,
        priority=1,
    )
    colosseum_only = AssetCandidate(
        candidate_id="pexels_colosseum",
        slot_id=slot.slot_id,
        provider="pexels",
        asset_type="image",
        preview_url="https://images.pexels.test/colosseum.jpg",
        source_url="https://www.pexels.com/photo/colosseum-1/",
        source_title="Ancient Roman Colosseum amphitheatre arches",
        source_alt="Ancient Roman Colosseum amphitheatre arches",
        width=1800,
        height=1200,
        raw_metadata={"query": "Roman Colosseum lion tiger fight"},
    )
    tiger_and_lion = AssetCandidate(
        candidate_id="pexels_tiger_lion",
        slot_id=slot.slot_id,
        provider="pexels",
        asset_type="image",
        preview_url="https://images.pexels.test/tiger-lion.jpg",
        source_url="https://www.pexels.com/photo/tiger-lion-11/",
        source_title="Bengal tiger and African lion standing in a wildlife scene",
        source_alt="Bengal tiger and African lion standing in a wildlife scene",
        width=1800,
        height=1200,
        raw_metadata={"query": "tiger lion wildlife"},
    )

    ranked = AssetSelector().rank_candidates(
        slot=slot,
        candidates=[colosseum_only, tiger_and_lion],
    )
    colosseum_assessment = AssetSelector().score_candidate(
        slot=slot,
        candidate=colosseum_only,
    )

    assert ranked[0].candidate.candidate_id == "pexels_tiger_lion"
    assert ranked[0].assessment.passed is True
    assert colosseum_assessment.passed is False


def test_pexels_selector_rejects_animal_objects_for_real_animal_photo_slots() -> None:
    slot = VisualSlotPlan(
        slot_id="asset_slot_animals",
        section_id="section_animals",
        target_block_id="section_animals_p1",
        paragraph_index=1,
        anchor_hash="hash_animals",
        paragraph_excerpt="古罗马斗兽场记录里，老虎和狮子的直接对决经常被拿来比较胜率。",
        visual_intent="展示老虎和狮子的真实动物场景。",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["Colosseum battle lion tiger"],
        generation_prompt="老虎与狮子真实照片。",
        negative_prompt="cartoon, icon, svg, diagram, chart, text, watermark",
        alt_text="老虎与狮子真实照片",
        caption="老虎和狮子的真实动物场景。",
        provider_preference=["pexels"],
        aspect_ratio="16:9",
        must_include=[],
        must_avoid=[],
        match_threshold=75,
        priority=1,
    )
    object_candidate = AssetCandidate(
        candidate_id="pexels_tiger_pendant",
        slot_id=slot.slot_id,
        provider="pexels",
        asset_type="image",
        preview_url="https://images.pexels.test/tiger-pendant.jpg",
        source_url="https://www.pexels.com/photo/tiger-pendant-on-chain/",
        source_title="Tiger pendant on a chain",
        source_alt="Tiger pendant on a chain",
        width=1800,
        height=1200,
        raw_metadata={"query": "Colosseum battle lion tiger"},
    )

    assessment = AssetSelector().score_candidate(slot=slot, candidate=object_candidate)

    assert assessment.passed is False
