from app.services.editorial.style_presets import ArticleStyleResolver
from app.workflows.article_creation.runner import _fallback_section_markdown, _fallback_title


def test_style_resolver_returns_default_profile_when_user_does_not_select_style() -> None:
    resolved = ArticleStyleResolver().resolve(article_style=None, tone=None)

    assert resolved.source == "default"
    assert resolved.profile.id == "default"
    assert resolved.profile.version == "style_v1"
    assert resolved.profile.label == "默认智能风格"
    assert "默认智能风格" in resolved.prompt_instruction
    assert resolved.profile.body_rules.max_paragraph_chars > 0


def test_style_resolver_keeps_style_boundaries_when_tone_overrides_voice() -> None:
    resolved = ArticleStyleResolver().resolve(
        article_style="deep_analysis",
        tone="专业、克制、适合行业分析",
    )

    assert resolved.source == "user_selected"
    assert resolved.profile.id == "deep_analysis"
    assert resolved.profile.label == "深度分析型"
    assert "专业、克制、适合行业分析" in resolved.profile.tone_profile.voice
    assert "clickbait_risk" in resolved.profile.quality_rules.blocking_issue_codes
    assert "事实" in resolved.prompt_instruction


def test_body_fallback_reflects_opinion_case_and_light_styles() -> None:
    cases = [
        ("deep_analysis", "内容团队"),
        ("opinion_column", "判断框架"),
        ("case_review", "案例复盘"),
        ("light_social", "小动作"),
    ]

    for style_id, expected_phrase in cases:
        profile = ArticleStyleResolver().resolve(article_style=style_id, tone=None).profile
        markdown = _fallback_section_markdown(
            "风格一致性检查",
            "AI 内容生产流程",
            ["关键动作", "边界"],
            profile=profile,
        )

        assert expected_phrase in markdown
        assert "通用长文" not in markdown


def test_fallback_title_and_closing_meet_quality_signals() -> None:
    profile = ArticleStyleResolver().resolve(article_style="story_insight", tone=None).profile
    topic = "普通创作者如何把 AI 写作从凑字数变成稳定产出好文章的系统"

    title = _fallback_title(topic=topic, profile=profile)
    markdown = _fallback_section_markdown(
        "回到今天能做的一件事",
        topic,
        ["读者行动", "情绪回扣", "可复用洞察"],
        profile=profile,
        is_last=True,
    )

    assert len(title) <= 34
    assert "普通创作" in title
    assert "用AI停止凑字数" in title
    assert "行动" in title
    assert "重新理解" in title
    assert "你最想" in markdown
    assert "？" in markdown
