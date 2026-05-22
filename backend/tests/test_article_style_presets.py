from app.services.editorial.style_presets import ArticleStyleResolver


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
