from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ArticleStylePreset = Literal[
    "default",
    "practical_guide",
    "deep_analysis",
    "story_insight",
    "opinion_column",
    "case_review",
    "light_social",
]
StyleSource = Literal["default", "user_selected", "legacy_default"]

STYLE_VERSION = "style_v1"


class ToneProfile(BaseModel):
    voice: str
    rhythm: str
    paragraph_style: str
    avoid: list[str] = Field(default_factory=list)


class TitleStyleRules(BaseModel):
    required_signals: list[str] = Field(default_factory=list)
    allowed_patterns: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)
    clickbait_tolerance: Literal["low", "medium"] = "low"


class OutlineStyleRules(BaseModel):
    preferred_structure: list[str]
    required_sections: list[str] = Field(default_factory=list)
    pacing: str
    example_requirement: str


class BodyStyleRules(BaseModel):
    opening_rule: str
    section_rule: str
    evidence_rule: str
    action_rule: str
    closing_rule: str
    max_paragraph_chars: int


class VisualStyleRules(BaseModel):
    preferred_visual_roles: list[str] = Field(default_factory=list)
    preferred_visual_types: list[str] = Field(default_factory=list)
    avoid_visual_types: list[str] = Field(default_factory=list)
    caption_strategy: str


class QualityStyleRules(BaseModel):
    blocking_issue_codes: list[str] = Field(default_factory=list)
    weighted_dimensions: dict[str, int] = Field(default_factory=dict)
    repair_hints: list[str] = Field(default_factory=list)


class ArticleStyleProfile(BaseModel):
    id: ArticleStylePreset
    version: str = STYLE_VERSION
    label: str
    description: str
    use_cases: list[str]
    tone_profile: ToneProfile
    title_rules: TitleStyleRules
    outline_rules: OutlineStyleRules
    body_rules: BodyStyleRules
    visual_rules: VisualStyleRules
    quality_rules: QualityStyleRules


class ResolvedArticleStyle(BaseModel):
    source: StyleSource
    profile: ArticleStyleProfile
    prompt_instruction: str


STYLE_PRESETS: dict[str, ArticleStyleProfile] = {
    "default": ArticleStyleProfile(
        id="default",
        label="默认智能风格",
        description="自动平衡专业性、可读性和行动建议，适合用户不确定风格时使用。",
        use_cases=["通用长文", "公众号长文", "知识分享"],
        tone_profile=ToneProfile(
            voice="专业但易懂、自然可信",
            rhythm="痛点、洞察、方法、示例、行动",
            paragraph_style="短段落，移动端易扫读",
            avoid=["报告腔", "空泛口号", "无法兑现的承诺"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["痛点", "行动承诺"],
            allowed_patterns=["痛点行动型", "观点型", "方法型"],
            forbidden_patterns=["震惊体", "绝对化承诺"],
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["痛点", "洞察", "方法", "示例", "行动"],
            required_sections=["方法", "行动"],
            pacing="先共鸣，再解释，最后给出行动路径。",
            example_requirement="至少安排一个具体场景或例子。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="用读者熟悉的问题或场景开篇。",
            section_rule="每节围绕一个明确观点展开。",
            evidence_rule="低风险经验表达可以直接写，高风险事实必须降调。",
            action_rule="至少给出一个读者可以尝试的动作。",
            closing_rule="结尾回到读者下一步行动。",
            max_paragraph_chars=240,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["scene", "structure", "summary"],
            preferred_visual_types=["real_photo", "diagram", "concept_svg"],
            avoid_visual_types=["unrelated_stock"],
            caption_strategy="说明图片与当前段落的关系。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["clickbait_risk", "generic_opening"],
            weighted_dimensions={"usefulness": 35, "clarity": 30, "trust": 20, "visual_fit": 15},
            repair_hints=["补充具体场景", "增加行动建议", "降低夸张承诺"],
        ),
    ),
    "practical_guide": ArticleStyleProfile(
        id="practical_guide",
        label="实用方法型",
        description="适合教程、工具、效率、运营方法等读者看完就要照做的文章。",
        use_cases=["工具教程", "效率方法", "运营指南", "写作方法"],
        tone_profile=ToneProfile(
            voice="清晰、直接、可信",
            rhythm="问题、原则、步骤、示例、清单",
            paragraph_style="短段落，步骤清楚，列表友好",
            avoid=["空泛趋势", "只有理念没有动作", "复杂术语堆叠"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["方法", "步骤", "清单", "路径", "行动"],
            allowed_patterns=["实用方法型", "实用步骤型", "痛点方法型"],
            forbidden_patterns=["空泛趋势型", "纯观点型"],
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["问题", "原则", "步骤", "示例", "行动清单"],
            required_sections=["步骤", "示例", "行动清单"],
            pacing="先指出卡点，再给出可执行路径。",
            example_requirement="每个主要方法至少配一个具体场景或动作。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="直接写读者当前卡住的问题。",
            section_rule="每节包含一个方法、一个例子和一个可执行动作。",
            evidence_rule="不需要堆数据，但要说明适用条件。",
            action_rule="必须给步骤、清单或操作建议。",
            closing_rule="用今日可执行清单收尾。",
            max_paragraph_chars=220,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["structure", "summary", "cta"],
            preferred_visual_types=["diagram", "chart", "concept_svg", "icon"],
            avoid_visual_types=["humor_meme"],
            caption_strategy="用 caption 强化步骤或清单。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["method_missing", "example_missing", "action_missing"],
            weighted_dimensions={
                "actionability": 45,
                "clarity": 25,
                "specificity": 20,
                "trust": 10,
            },
            repair_hints=["补步骤", "补例子", "补可执行清单"],
        ),
    ),
    "deep_analysis": ArticleStyleProfile(
        id="deep_analysis",
        label="深度分析型",
        description="适合行业趋势、技术判断、商业模式和产品分析。",
        use_cases=["行业分析", "技术趋势", "商业判断", "产品战略"],
        tone_profile=ToneProfile(
            voice="专业、克制、审慎、可信",
            rhythm="现象、机制、影响、边界、判断",
            paragraph_style="论证清晰，段落不拖沓",
            avoid=["标题党", "无来源数据", "强因果断言"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["判断", "机制", "边界"],
            allowed_patterns=["深度分析型", "机制解释型", "审慎判断型"],
            forbidden_patterns=["震惊体", "必然体", "绝对化预测"],
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["现象", "机制", "影响", "边界", "判断"],
            required_sections=["机制", "边界"],
            pacing="先定义问题，再拆机制，最后给判断。",
            example_requirement="至少给一个可理解的业务或使用场景。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="用清晰问题或现象开篇，避免煽动。",
            section_rule="区分事实、推断和观点。",
            evidence_rule="具体数字、政策、价格、法律、金融、医学内容必须降调或要求来源。",
            action_rule="给出审慎判断和观察指标。",
            closing_rule="以边界和下一步观察收尾。",
            max_paragraph_chars=260,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["structure", "contrast", "proof"],
            preferred_visual_types=["diagram", "chart", "concept_svg"],
            avoid_visual_types=["humor_meme", "generic_stock"],
            caption_strategy="解释结构、因果链或边界。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["clickbait_risk", "unsupported_metric", "high_risk_claim"],
            weighted_dimensions={"trust": 40, "depth": 30, "clarity": 20, "visual_fit": 10},
            repair_hints=["补事实边界", "降低强判断", "区分事实和观点"],
        ),
    ),
    "story_insight": ArticleStyleProfile(
        id="story_insight",
        label="故事洞察型",
        description="适合个人成长、经验复盘、职场和创作者经历。",
        use_cases=["个人经验", "职场复盘", "成长感悟", "创作者故事"],
        tone_profile=ToneProfile(
            voice="自然、有经验感、有共鸣",
            rhythm="场景、困扰、洞察、方法、回扣",
            paragraph_style="像真人讲述，段落短而有画面感",
            avoid=["报告腔", "过度鸡汤", "空泛抒情"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["场景", "转折", "洞察"],
            allowed_patterns=["故事转折型", "场景洞察型", "经验复盘型"],
            forbidden_patterns=["纯教程型", "宏大趋势型"],
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["具体场景", "真实困扰", "关键变化", "可复用方法", "回到读者"],
            required_sections=["具体场景", "可复用方法"],
            pacing="先代入，再抽象，最后回到读者。",
            example_requirement="开篇必须有具体场景。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="用读者熟悉的日常场景开篇。",
            section_rule="每节先写具体细节，再提炼观点。",
            evidence_rule="经验性表达要真诚，避免伪造经历。",
            action_rule="方法要轻，不要变成硬教程。",
            closing_rule="回扣开篇场景，并提出互动问题。",
            max_paragraph_chars=220,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["scene", "emotion", "reflection"],
            preferred_visual_types=["real_photo", "generated_image", "concept_svg"],
            avoid_visual_types=["chart"],
            caption_strategy="强化读者代入和情绪共鸣。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["generic_opening"],
            weighted_dimensions={
                "empathy": 35,
                "insight": 25,
                "specificity": 25,
                "actionability": 15,
            },
            repair_hints=["补具体场景", "补真实细节", "结尾回扣开篇"],
        ),
    ),
    "opinion_column": ArticleStyleProfile(
        id="opinion_column",
        label="观点评论型",
        description="适合热点评论、认知差和反常识观点。",
        use_cases=["热点评论", "观点文章", "认知差分析"],
        tone_profile=ToneProfile(
            voice="鲜明、克制、有边界",
            rhythm="判断、原因、论据、反方、行动",
            paragraph_style="句子有力度，但不攻击",
            avoid=["人身攻击", "无依据指控", "绝对化"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["判断", "冲突", "问题"],
            allowed_patterns=["观点冲突型", "反常识型", "判断型"],
            forbidden_patterns=["人身攻击型", "阴谋论型"],
            clickbait_tolerance="medium",
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=[
                "争议或判断",
                "被忽略的问题",
                "核心论据",
                "边界或反方",
                "读者行动",
            ],
            required_sections=["核心论据", "边界或反方"],
            pacing="先亮判断，再给证据和边界。",
            example_requirement="至少给一个具体场景或反例。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="快速亮出判断或问题。",
            section_rule="每节围绕一个论点，不堆情绪。",
            evidence_rule="涉及具体对象和事实时必须谨慎。",
            action_rule="给出读者可采取的判断框架。",
            closing_rule="回到读者立场和下一步判断。",
            max_paragraph_chars=230,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["contrast", "structure", "emotion"],
            preferred_visual_types=["diagram", "concept_svg", "real_photo"],
            avoid_visual_types=["humor_meme"],
            caption_strategy="强化观点对比或论证结构。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["unsupported_accusation", "clickbait_risk"],
            weighted_dimensions={"argument": 35, "boundary": 25, "clarity": 25, "trust": 15},
            repair_hints=["补反方视角", "降低绝对化", "补论据"],
        ),
    ),
    "case_review": ArticleStyleProfile(
        id="case_review",
        label="案例复盘型",
        description="适合产品案例、创业复盘、营销案例和项目总结。",
        use_cases=["产品案例", "项目复盘", "营销复盘", "创业案例"],
        tone_profile=ToneProfile(
            voice="具体、复盘式、可迁移",
            rhythm="背景、动作、结果、教训、清单",
            paragraph_style="事实和启发分开写",
            avoid=["伪造数据", "只讲故事不复盘", "结果夸大"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["案例", "复盘", "教训", "结果"],
            allowed_patterns=["案例复盘型", "项目拆解型", "经验迁移型"],
            forbidden_patterns=["空泛方法型"],
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["案例背景", "关键动作", "结果反馈", "成败原因", "可复用清单"],
            required_sections=["关键动作", "成败原因", "可复用清单"],
            pacing="先讲发生了什么，再讲学到什么。",
            example_requirement="必须围绕案例动作展开。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="交代案例背景和复盘问题。",
            section_rule="每节区分事实、动作和启发。",
            evidence_rule="数据不足时明确使用假设性拆解或经验复盘。",
            action_rule="提炼可迁移清单。",
            closing_rule="用复盘教训和适用条件收尾。",
            max_paragraph_chars=240,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["timeline", "structure", "summary"],
            preferred_visual_types=["diagram", "chart", "concept_svg", "real_photo"],
            avoid_visual_types=["humor_meme"],
            caption_strategy="说明案例阶段或复盘结论。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["case_fact_missing", "lesson_missing"],
            weighted_dimensions={"specificity": 35, "lesson": 30, "trust": 20, "clarity": 15},
            repair_hints=["补案例动作", "补复盘教训", "说明适用边界"],
        ),
    ),
    "light_social": ArticleStyleProfile(
        id="light_social",
        label="轻松口语型",
        description="适合轻阅读、社媒传播和泛知识内容。",
        use_cases=["轻内容", "生活方式", "社媒传播", "泛知识"],
        tone_profile=ToneProfile(
            voice="轻松、自然、口语化但不低幼",
            rhythm="轻松切入、常见问题、简单判断、小建议、互动",
            paragraph_style="短句短段，扫读友好",
            avoid=["强行玩梗", "过度娱乐化", "没有实际价值"],
        ),
        title_rules=TitleStyleRules(
            required_signals=["轻松", "问题", "建议"],
            allowed_patterns=["轻松问题型", "口语建议型", "社媒传播型"],
            forbidden_patterns=["严肃报告型", "过度标题党"],
            clickbait_tolerance="medium",
        ),
        outline_rules=OutlineStyleRules(
            preferred_structure=["轻松切入", "常见问题", "简单判断", "小建议", "互动收尾"],
            required_sections=["小建议", "互动收尾"],
            pacing="轻快进入，快速给价值。",
            example_requirement="至少一个日常小场景。",
        ),
        body_rules=BodyStyleRules(
            opening_rule="用轻松但具体的日常切入。",
            section_rule="短段落，少术语，多人话。",
            evidence_rule="不牺牲事实可信度。",
            action_rule="给简单建议，不制造压力。",
            closing_rule="用自然互动问题收尾。",
            max_paragraph_chars=180,
        ),
        visual_rules=VisualStyleRules(
            preferred_visual_roles=["scene", "emotion", "cta"],
            preferred_visual_types=["real_photo", "icon", "concept_svg", "humor_meme"],
            avoid_visual_types=["dense_chart"],
            caption_strategy="短句 caption，强化轻松感和互动。",
        ),
        quality_rules=QualityStyleRules(
            blocking_issue_codes=["no_reader_value"],
            weighted_dimensions={
                "readability": 40,
                "usefulness": 25,
                "naturalness": 25,
                "trust": 10,
            },
            repair_hints=["缩短段落", "去掉硬梗", "补实际建议"],
        ),
    ),
}


class ArticleStyleResolver:
    def resolve(self, *, article_style: str | None, tone: str | None) -> ResolvedArticleStyle:
        source: StyleSource = "legacy_default" if article_style is None else "user_selected"
        style_id = article_style or "default"
        if style_id not in STYLE_PRESETS:
            style_id = "default"
            source = "legacy_default"
        if style_id == "default":
            source = "default"

        profile = STYLE_PRESETS[style_id]
        if tone:
            profile = profile.model_copy(
                deep=True,
                update={
                    "tone_profile": profile.tone_profile.model_copy(
                        update={"voice": f"{profile.tone_profile.voice}；用户补充语气：{tone}"}
                    )
                },
            )
        return ResolvedArticleStyle(
            source=source,
            profile=profile,
            prompt_instruction=_build_prompt_instruction(profile),
        )

    def from_payload(self, payload: dict) -> ResolvedArticleStyle:
        snapshot = payload.get("style_profile_snapshot")
        if isinstance(snapshot, dict):
            try:
                profile = ArticleStyleProfile.model_validate(snapshot)
                return ResolvedArticleStyle(
                    source=_style_source(payload.get("style_source")),
                    profile=profile,
                    prompt_instruction=_build_prompt_instruction(profile),
                )
            except ValueError:
                pass
        article_style = payload.get("article_style")
        tone = payload.get("tone")
        return self.resolve(
            article_style=article_style if isinstance(article_style, str) else None,
            tone=tone if isinstance(tone, str) else None,
        )


def style_summary(resolved: ResolvedArticleStyle) -> dict[str, str]:
    return {
        "id": resolved.profile.id,
        "article_style": resolved.profile.id,
        "version": resolved.profile.version,
        "style_version": resolved.profile.version,
        "label": resolved.profile.label,
        "style_label": resolved.profile.label,
        "source": resolved.source,
        "style_source": resolved.source,
    }


def _style_source(value: object) -> StyleSource:
    return value if value in {"default", "user_selected", "legacy_default"} else "legacy_default"


def _build_prompt_instruction(profile: ArticleStyleProfile) -> str:
    return (
        f"文章风格：{profile.label}（{profile.id}/{profile.version}）。\n"
        f"适用场景：{'、'.join(profile.use_cases)}。\n"
        f"语气：{profile.tone_profile.voice}；节奏：{profile.tone_profile.rhythm}；"
        f"段落：{profile.tone_profile.paragraph_style}。\n"
        f"标题规则：必须体现{'、'.join(profile.title_rules.required_signals)}；"
        f"可用模式：{'、'.join(profile.title_rules.allowed_patterns)}；"
        "避免："
        f"{'、'.join(profile.title_rules.forbidden_patterns + profile.tone_profile.avoid)}。\n"
        f"结构规则：按{' -> '.join(profile.outline_rules.preferred_structure)}组织；"
        f"必要章节：{'、'.join(profile.outline_rules.required_sections)}；"
        f"{profile.outline_rules.example_requirement}\n"
        f"正文规则：{profile.body_rules.opening_rule}"
        f"{profile.body_rules.section_rule}{profile.body_rules.action_rule}"
        f"{profile.body_rules.closing_rule}\n"
        f"事实边界：{profile.body_rules.evidence_rule}\n"
        f"配图倾向：角色{'、'.join(profile.visual_rules.preferred_visual_roles)}；"
        f"类型{'、'.join(profile.visual_rules.preferred_visual_types)}。\n"
        f"质量门：阻断问题{'、'.join(profile.quality_rules.blocking_issue_codes)}。"
    )
