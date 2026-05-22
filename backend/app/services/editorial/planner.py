from __future__ import annotations

from typing import Any

from app.ai.editorial_schemas import (
    ClosingReflection,
    EditorialBrief,
    OpeningHook,
    ReaderJourneyPlan,
    ReaderJourneyStep,
)
from app.services.editorial.style_presets import ArticleStyleResolver


class EditorialPlanner:
    def build_brief(self, payload: dict[str, Any]) -> EditorialBrief:
        topic = str(payload.get("topic") or "未命名选题").strip()
        audience = str(payload.get("audience") or "中文读者").strip()
        tone = str(payload.get("tone") or "亲切自然").strip()
        target_platform = str(payload.get("target_platform") or "wechat_longform").strip()
        expected_length = _positive_int(payload.get("expected_length"), default=3000)
        resolved_style = ArticleStyleResolver().from_payload(payload)
        profile = resolved_style.profile
        pain_points = _pain_points_for(topic=topic, audience=audience)
        motivations = _motivations_for(topic=topic, audience=audience)
        return EditorialBrief(
            topic=topic,
            audience=audience,
            tone=tone,
            target_platform=target_platform,
            expected_length=expected_length,
            article_style=profile.id,
            style_label=profile.label,
            style_version=profile.version,
            reader_pain_points=pain_points,
            reader_motivations=motivations,
            content_promise=_content_promise(topic=topic, pain_points=pain_points),
            authenticity_guidelines=[
                "先写读者熟悉的日常场景，再进入观点。",
                "每个判断尽量配一个具体例子或动作。",
                "避免无法兑现的绝对化承诺。",
                "段落保持短小，适合移动端扫读。",
            ],
            style_guidelines=[
                resolved_style.prompt_instruction,
                *profile.quality_rules.repair_hints,
            ],
        )

    def build_reader_journey(self, brief: EditorialBrief) -> ReaderJourneyPlan:
        opening_scene = (
            f"读者在一天快结束时又收藏了几条关于「{brief.topic}」的内容，"
            "却还没有决定明天先做哪一件事。"
        )
        return ReaderJourneyPlan(
            opening_hook=OpeningHook(
                technique="daily_scene",
                scene=opening_scene,
                reader_emotion="熟悉、轻微焦虑、希望找到可执行路径",
                avoid_openings=["随着时代的发展", "近年来", "在当今社会", "众所周知"],
            ),
            steps=[
                ReaderJourneyStep(
                    stage="pain",
                    reader_question="为什么我明明很努力收集信息，行动却没有增加？",
                    article_job="把读者的真实困扰说清楚。",
                    target_effect="让读者觉得文章理解自己的处境。",
                ),
                ReaderJourneyStep(
                    stage="insight",
                    reader_question="这个问题真正卡在哪里？",
                    article_job="给出一个清晰观点，而不是堆概念。",
                    target_effect="让读者记住一个可以复述的判断。",
                ),
                ReaderJourneyStep(
                    stage="method",
                    reader_question="我现在能怎么做？",
                    article_job="拆成步骤、清单或具体动作。",
                    target_effect="让读者看完能马上尝试。",
                ),
                ReaderJourneyStep(
                    stage="example",
                    reader_question="这个方法放到日常里是什么样？",
                    article_job="提供一个具体场景或实例。",
                    target_effect="降低理解成本和执行阻力。",
                ),
                ReaderJourneyStep(
                    stage="reflection",
                    reader_question="这件事对我有什么长期意义？",
                    article_job="回扣开篇，给出走心感悟和互动问题。",
                    target_effect="促成评论、收藏或下一步行动。",
                ),
            ],
            closing_reflection=ClosingReflection(
                insight=f"真正有价值的「{brief.topic}」不是多收集一点资料，而是多完成一个小动作。",
                action_suggestion="今天只挑一条最有价值的资料，把它转成一个明天能完成的小任务。",
                interaction_question="你现在收藏夹里，哪一条最值得被转成行动？",
            ),
        )


def _positive_int(value: object, *, default: int) -> int:
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _pain_points_for(*, topic: str, audience: str) -> list[str]:
    text = f"{topic} {audience}"
    if "知识管理" in text or "收藏" in text or "资料" in text:
        return [
            "收藏了很多资料，但很少真正转成行动。",
            "信息越多越焦虑，不知道下一步先做什么。",
            "工具很多，却缺少稳定复盘和执行闭环。",
        ]
    if "写作" in text or "创作" in text:
        return [
            "想持续输出，但经常卡在选题、结构和素材上。",
            "担心内容像模板，缺少真实观点和个人经验。",
        ]
    return [
        f"对「{topic}」感兴趣，但缺少和自己日常相关的切入点。",
        "知道应该改变，却缺少可以马上尝试的小步骤。",
    ]


def _motivations_for(*, topic: str, audience: str) -> list[str]:
    text = f"{topic} {audience}"
    motivations = ["节省判断成本", "获得可执行方法", "看见真实例子"]
    if "自媒体" in text or "创作者" in text:
        motivations.append("提升内容表达质量")
    if "知识" in text or "资料" in text:
        motivations.append("把收藏转化为输出或行动")
    return motivations


def _content_promise(*, topic: str, pain_points: list[str]) -> str:
    pain = pain_points[0] if pain_points else "问题"
    return f"围绕「{topic}」，解释「{pain}」背后的原因，并给出可落地的行动路径。"
