from pathlib import Path

from app.ai.schemas import (
    AssetCandidate,
    AssetMatchAssessment,
    BodyResult,
    BodySection,
    MarkdownSemanticBlock,
    OutlineResult,
    OutlineSection,
    SelectedAssetCandidate,
    TitleBrief,
    TitleCandidate,
    TitleResult,
    VisualAssetPlan,
    VisualSlotPlan,
)
from app.services.editorial.claims import ClaimLedgerBuilder
from app.services.editorial.evals import EditorialEvalRunner
from app.services.editorial.planner import EditorialPlanner
from app.services.editorial.quality import (
    BodyQualityGate,
    FinalEditorialQualityGate,
    OutlineQualityGate,
    TitleQualityGate,
)
from app.services.editorial.visuals import VisualNarrativeGate, VisualNarrativePlanner
from app.services.images.quality import VisionQualityGate


def test_editorial_prompt_templates_are_versioned() -> None:
    prompt_dir = Path(__file__).resolve().parents[1] / "app" / "ai" / "prompts"
    expected_files = {
        "title_agent_v1.md",
        "outline_agent_v1.md",
        "body_agent_v1.md",
        "asset_analysis_agent_v1.md",
        "asset_generation_agent_v1.md",
        "title_repair_v1.md",
        "outline_repair_v1.md",
        "body_repair_v1.md",
        "editorial_quality_gate_v1.md",
    }

    for filename in expected_files:
        path = prompt_dir / filename
        assert path.exists(), filename
        content = path.read_text(encoding="utf-8")
        assert "版本" in content
        assert "结构化" in content or "质量门" in content


def test_editorial_planner_builds_reader_brief_and_journey() -> None:
    planner = EditorialPlanner()

    brief = planner.build_brief(
        {
            "topic": "AI 如何改变个人知识管理",
            "audience": "经常收藏资料但很少复盘的中文自媒体读者",
            "tone": "亲切自然",
            "target_platform": "wechat_longform",
            "expected_length": 3000,
        }
    )
    journey = planner.build_reader_journey(brief)

    assert brief.topic == "AI 如何改变个人知识管理"
    assert brief.target_platform == "wechat_longform"
    assert brief.reader_pain_points
    assert "收藏" in brief.reader_pain_points[0]
    assert journey.opening_hook.technique == "daily_scene"
    assert journey.steps[0].stage == "pain"
    assert journey.closing_reflection.interaction_question


def test_title_quality_gate_rejects_empty_hook_and_clickbait_risk() -> None:
    result = TitleResult(
        brief=TitleBrief(
            topic="AI 写作",
            audience="中文读者",
            angle="泛泛讨论",
            tone="专业",
        ),
        candidates=[
            TitleCandidate(
                id="title_1",
                title="震惊！AI 写作让所有人立刻涨粉100倍",
                style="标题党",
                reason="夸张承诺",
                attraction_score=99,
                relevance_score=55,
            )
        ],
        recommended_candidate_id="title_1",
    )
    brief = EditorialPlanner().build_brief({"topic": "AI 写作", "audience": "内容创作者"})

    report = TitleQualityGate().check(title_result=result, brief=brief)

    assert not report.passed
    assert report.score < 75
    assert "clickbait_risk" in report.issue_codes
    assert "pain_point_missing" in report.issue_codes


def test_outline_and_body_quality_gates_detect_empty_content_patterns() -> None:
    brief = EditorialPlanner().build_brief(
        {"topic": "AI 知识管理", "audience": "知识工作者", "tone": "亲切自然"}
    )
    journey = EditorialPlanner().build_reader_journey(brief)
    outline = OutlineResult(
        outline=[
            OutlineSection(
                id="section_1",
                title="趋势介绍",
                goal="介绍趋势",
                key_points=["AI 很重要", "未来会变化"],
                expected_words=800,
            )
        ],
        summary="介绍 AI 趋势。",
    )
    body = BodyResult(
        sections=[
            BodySection(
                section_id="section_1",
                title="趋势介绍",
                markdown=(
                    "## 趋势介绍\n\n"
                    "随着时代的发展，AI 知识管理越来越重要。它可以赋能个人成长，"
                    "提升效率，打造闭环，实现价值，带来长期复利。"
                ),
                word_count=58,
            )
        ],
        full_markdown=(
            "# AI 知识管理\n\n"
            "## 趋势介绍\n\n"
            "随着时代的发展，AI 知识管理越来越重要。它可以赋能个人成长，"
            "提升效率，打造闭环，实现价值，带来长期复利。"
        ),
    )

    outline_report = OutlineQualityGate().check(
        outline_result=outline,
        brief=brief,
        journey=journey,
    )
    body_report = BodyQualityGate().check(
        body_result=body,
        outline_result=outline,
        brief=brief,
        journey=journey,
    )

    assert not outline_report.passed
    assert "example_missing" in outline_report.issue_codes
    assert not body_report.passed
    assert "generic_opening" in body_report.issue_codes
    assert "example_missing" in body_report.section_reports[0].issue_codes
    assert body_report.section_reports[0].repair_suggestions


def test_claim_ledger_extracts_and_handles_high_risk_claims() -> None:
    body = BodyResult(
        sections=[
            BodySection(
                section_id="section_1",
                title="效果",
                markdown=(
                    "## 效果\n\n"
                    "2026年所有公司都会全面采用这套 AI 流程，效率一定提升300%。"
                    "医学、金融和法律建议也可以完全交给 AI 决策。"
                ),
                word_count=66,
            )
        ],
        full_markdown=(
            "# 效果\n\n"
            "2026年所有公司都会全面采用这套 AI 流程，效率一定提升300%。"
            "医学、金融和法律建议也可以完全交给 AI 决策。"
        ),
    )

    ledger = ClaimLedgerBuilder().build(body)
    checked = ClaimLedgerBuilder().check(ledger)

    assert ledger.high_risk_count >= 2
    assert any(item.risk_level == "high" for item in ledger.items)
    assert checked.unresolved_high_risk_count == 0
    assert all(item.action in {"downgrade", "needs_source", "keep"} for item in checked.items)


def test_visual_narrative_gate_adds_story_roles_and_rejects_generic_slots() -> None:
    block = MarkdownSemanticBlock(
        block_id="section_1_p1",
        section_id="section_1",
        section_title="行动闭环",
        block_type="paragraph",
        paragraph_index=1,
        text="读者把收藏的资料转化为下周可执行的三个小任务。",
        excerpt="读者把收藏的资料转化为下周可执行的三个小任务。",
        anchor_hash="hash_1",
        start_offset=0,
        end_offset=24,
        word_count=24,
    )
    plan = VisualAssetPlan(
        slots=[
            VisualSlotPlan(
                slot_id="asset_slot_1",
                section_id="section_1",
                target_block_id="section_1_p1",
                paragraph_index=1,
                anchor_hash="hash_1",
                paragraph_excerpt="读者把收藏的资料转化为下周可执行的三个小任务。",
                visual_intent="相关配图",
                visual_type="real_photo",
                placement_kind="inline",
                insertion_rule="after_paragraph",
                search_queries=["office work"],
                generation_prompt="office work",
                alt_text="相关配图",
                caption="一张相关配图。",
                provider_preference=["pexels"],
                must_include=[],
                must_avoid=[],
                match_threshold=75,
                priority=1,
            )
        ]
    )
    brief = EditorialPlanner().build_brief({"topic": "AI 知识管理", "audience": "知识工作者"})
    journey = EditorialPlanner().build_reader_journey(brief)

    enriched = VisualNarrativePlanner().enrich_plan(
        plan=plan,
        brief=brief,
        journey=journey,
        semantic_blocks=[block],
    )
    report = VisualNarrativeGate().check(plan=enriched, semantic_blocks=[block])

    constraints = enriched.slots[0].provider_constraints
    assert constraints["story_role"] in {"method", "scene"}
    assert constraints["vision_check_required"] is True
    assert not report.passed
    assert "generic_stock_risk" in report.issue_codes
    assert "caption_relation_missing" in report.issue_codes


def test_vision_quality_gate_rejects_candidate_missing_required_entities() -> None:
    slot = VisualSlotPlan(
        slot_id="asset_slot_1",
        section_id="section_1",
        target_block_id="section_1_p1",
        paragraph_index=1,
        anchor_hash="hash_1",
        paragraph_excerpt="腾讯滨海大厦体现深圳科技企业的协作空间。",
        visual_intent="展示腾讯滨海大厦和深圳科技建筑",
        visual_type="real_photo",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=["Tencent Seafront Towers Shenzhen"],
        generation_prompt="Tencent Seafront Towers Shenzhen",
        alt_text="腾讯滨海大厦",
        caption="腾讯滨海大厦体现段落中的科技建筑语境。",
        provider_preference=["pexels"],
        must_include=["腾讯", "深圳"],
        must_avoid=["海滩"],
        match_threshold=75,
        priority=1,
        provider_constraints={"story_role": "proof", "vision_check_required": True},
    )
    selected = SelectedAssetCandidate(
        candidate=AssetCandidate(
            candidate_id="candidate_1",
            slot_id=slot.slot_id,
            provider="pexels",
            asset_type="image",
            preview_url="https://images.example.com/beach.jpg",
            source_url="https://www.pexels.com/photo/beach/",
            source_title="Quiet beach sunset",
            source_alt="A quiet beach during sunset",
            license_title="Pexels License",
            raw_metadata={"tags": ["beach", "sunset"]},
        ),
        assessment=AssetMatchAssessment(
            candidate_id="candidate_1",
            slot_id=slot.slot_id,
            semantic_score=74,
            visual_quality_score=85,
            placement_fit_score=80,
            source_reliability_score=90,
            final_score=76,
            passed=True,
        ),
    )

    result = VisionQualityGate().check(slot=slot, selected=selected)

    assert not result.passed
    assert result.required_entities_present is False
    assert result.forbidden_entities_absent is False
    assert result.action == "try_next_candidate"


def test_final_editorial_gate_and_eval_runner_score_article_quality() -> None:
    title_report = TitleQualityGate().check(
        title_result=TitleResult(
            brief=TitleBrief(
                topic="AI 知识管理",
                audience="知识工作者",
                angle="从收藏到行动",
                tone="亲切自然",
            ),
            candidates=[
                TitleCandidate(
                    id="title_1",
                    title="收藏越多越焦虑？用 AI 把资料变成下周行动",
                    style="痛点行动型",
                    reason="指出收藏焦虑，并给出行动承诺。",
                    attraction_score=92,
                    relevance_score=95,
                )
            ],
            recommended_candidate_id="title_1",
        ),
        brief=EditorialPlanner().build_brief({"topic": "AI 知识管理", "audience": "知识工作者"}),
    )
    body = BodyResult(
        sections=[
            BodySection(
                section_id="section_1",
                title="从一次收藏焦虑开始",
                markdown=(
                    "## 从一次收藏焦虑开始\n\n"
                    "你可能也有这样的晚上：收藏夹又多了十几篇文章，却不知道明天先做什么。"
                    "真正的问题不是资料太少，而是资料没有被转成一个可执行动作。\n\n"
                    "我的做法很简单：先让 AI 把资料压缩成三个判断，再选一个下周就能完成的小任务。"
                    "比如读完一篇效率文章后，不是继续收藏，而是生成一张明天会议可用的检查清单。\n\n"
                    "如果你现在打开收藏夹，哪一条最值得被转成行动？"
                ),
                word_count=166,
            )
        ],
        full_markdown=(
            "# 收藏越多越焦虑？用 AI 把资料变成下周行动\n\n"
            "## 从一次收藏焦虑开始\n\n"
            "你可能也有这样的晚上：收藏夹又多了十几篇文章，却不知道明天先做什么。"
            "真正的问题不是资料太少，而是资料没有被转成一个可执行动作。\n\n"
            "我的做法很简单：先让 AI 把资料压缩成三个判断，再选一个下周就能完成的小任务。"
            "比如读完一篇效率文章后，不是继续收藏，而是生成一张明天会议可用的检查清单。\n\n"
            "如果你现在打开收藏夹，哪一条最值得被转成行动？"
        ),
    )
    brief = EditorialPlanner().build_brief({"topic": "AI 知识管理", "audience": "知识工作者"})
    journey = EditorialPlanner().build_reader_journey(brief)
    outline = OutlineResult(
        outline=[
            OutlineSection(
                id="section_1",
                title="从一次收藏焦虑开始",
                goal="用日常场景切入，并给出行动方法",
                key_points=["收藏焦虑", "资料转行动", "下周任务"],
                expected_words=800,
            )
        ],
        summary="从痛点进入方法。",
    )
    body_report = BodyQualityGate().check(
        body_result=body,
        outline_result=outline,
        brief=brief,
        journey=journey,
    )
    final_report = FinalEditorialQualityGate().check(
        title_report=title_report,
        outline_report=OutlineQualityGate().check(
            outline_result=outline,
            brief=brief,
            journey=journey,
        ),
        body_report=body_report,
        claim_ledger=ClaimLedgerBuilder().check(ClaimLedgerBuilder().build(body)),
        visual_report=None,
        asset_results=[],
    )
    eval_result = EditorialEvalRunner().score_final_report(final_report)

    assert final_report.score >= 75
    assert final_report.passed
    assert eval_result["passed"] is True
    assert eval_result["score"] == final_report.score
