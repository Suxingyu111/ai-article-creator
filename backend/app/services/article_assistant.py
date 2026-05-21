from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleAssistantOperation, ArticleVersion
from app.models.enums import ArticleStatus, ArticleVersionStatus
from app.models.users import User
from app.schemas.articles import (
    ArticleAssistantActionCreate,
    ArticleAssistantApplyRequest,
    ArticleAssistantSuggestionRead,
    ArticleVersionCreatedResponse,
)
from app.services.membership import MembershipPolicyService


class ArticleAssistantService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        current_user: CurrentUser,
        settings: Settings,
    ) -> None:
        self.session = session
        self.current_user = current_user
        self.settings = settings

    async def create_suggestion(
        self,
        article_id: str,
        payload: ArticleAssistantActionCreate,
    ) -> ArticleAssistantSuggestionRead:
        user = await self._current_user_model()
        membership_service = MembershipPolicyService(session=self.session, settings=self.settings)
        await membership_service.ensure_entitlement_allowed(
            user=user,
            entitlement="ai_edit_assistant",
            detail="AI 编辑助手为 VIP 权益，请升级会员后使用。",
        )
        article = await self._get_owned_article(article_id)
        base_version = await self._get_owned_version(article, payload.version_id)
        selection = payload.selection
        original_text = selection.text.strip()
        if not original_text:
            raise AppError(
                status_code=422,
                code="assistant_selection_empty",
                detail="AI 编辑选区不能为空。",
            )
        suggested_text, summary = _suggest_text(
            text=original_text,
            action=payload.action,
            instruction=payload.instruction,
            tone=payload.tone,
        )
        response_json = {
            "original_text": original_text,
            "suggested_text": suggested_text,
            "change_summary": summary,
            "patch": {
                "operation": "replace_selection",
                "block_ids": selection.block_ids,
                "anchor_hash": selection.anchor_hash,
            },
            "risk_flags": [],
            "usage": {
                "model": "local-assistant-fallback",
                "input_tokens": len(original_text),
                "output_tokens": len(suggested_text),
            },
        }
        operation = ArticleAssistantOperation(
            id=new_prefixed_id("assist"),
            user_id=self.current_user.id,
            article_id=article.id,
            base_version_id=base_version.id if base_version is not None else None,
            action=payload.action,
            instruction=payload.instruction,
            selection_json=selection.model_dump(mode="json"),
            request_json=payload.model_dump(mode="json"),
            response_json=response_json,
            status="ready",
            risk_flags_json=[],
            usage_json=response_json["usage"],
        )
        self.session.add(operation)
        await self.session.flush()
        await membership_service.consume_or_record_usage(
            user=user,
            usage_type="ai_edit_assistant",
            amount=1,
            reason="article_assistant_suggestion",
            metadata={"article_id": article.id, "action": payload.action},
        )
        await self.session.commit()
        return _serialize_suggestion(operation)

    async def get_suggestion(
        self,
        article_id: str,
        suggestion_id: str,
    ) -> ArticleAssistantSuggestionRead:
        await self._get_owned_article(article_id)
        operation = await self._get_owned_operation(article_id, suggestion_id)
        return _serialize_suggestion(operation)

    async def apply_suggestion(
        self,
        article_id: str,
        suggestion_id: str,
        payload: ArticleAssistantApplyRequest,
    ) -> ArticleVersionCreatedResponse:
        article = await self._get_owned_article(article_id)
        operation = await self._get_owned_operation(article_id, suggestion_id)
        if operation.status != "ready":
            raise AppError(
                status_code=409,
                code="assistant_suggestion_not_ready",
                detail="当前 AI 建议不能重复应用。",
            )
        if operation.base_version_id != payload.base_version_id:
            raise AppError(
                status_code=409,
                code="assistant_version_conflict",
                detail="当前建议的基准版本已变化，请重新生成建议。",
            )
        base_version = await self._get_owned_version(article, payload.base_version_id)
        version_no = await self._next_version_no(article.id)
        version = ArticleVersion(
            id=new_prefixed_id("version"),
            article_id=article.id,
            version_no=version_no,
            title=article.title,
            outline_json=base_version.outline_json if base_version is not None else None,
            content_json=payload.content_json
            or {"type": "markdown", "markdown": payload.content_markdown},
            content_markdown=payload.content_markdown,
            status=ArticleVersionStatus.completed.value,
            created_by=self.current_user.id,
        )
        self.session.add(version)
        await self.session.flush()
        article.current_version_id = version.id
        article.status = ArticleStatus.completed.value
        operation.applied_version_id = version.id
        operation.status = "applied"
        await self.session.commit()
        return ArticleVersionCreatedResponse(
            article_id=article.id,
            version_id=version.id,
            version_no=version.version_no,
            status=ArticleVersionStatus(version.status),
        )

    async def reject_suggestion(
        self,
        article_id: str,
        suggestion_id: str,
    ) -> ArticleAssistantSuggestionRead:
        await self._get_owned_article(article_id)
        operation = await self._get_owned_operation(article_id, suggestion_id)
        if operation.status == "ready":
            operation.status = "rejected"
            await self.session.commit()
        return _serialize_suggestion(operation)

    async def _get_owned_article(self, article_id: str) -> Article:
        result = await self.session.execute(
            select(Article).where(Article.id == article_id, Article.user_id == self.current_user.id)
        )
        article = result.scalar_one_or_none()
        if article is None:
            raise AppError(
                status_code=404,
                code="article_not_found",
                detail="文章不存在或无权访问。",
            )
        return article

    async def _current_user_model(self) -> User:
        user = await self.session.get(User, self.current_user.id)
        if user is None:
            raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
        return user

    async def _get_owned_version(
        self,
        article: Article,
        version_id: str | None,
    ) -> ArticleVersion | None:
        if version_id is None:
            return None
        version = await self.session.get(ArticleVersion, version_id)
        if version is None or version.article_id != article.id:
            raise AppError(
                status_code=404,
                code="article_version_not_found",
                detail="文章版本不存在或无权访问。",
            )
        return version

    async def _get_owned_operation(
        self,
        article_id: str,
        suggestion_id: str,
    ) -> ArticleAssistantOperation:
        result = await self.session.execute(
            select(ArticleAssistantOperation).where(
                ArticleAssistantOperation.id == suggestion_id,
                ArticleAssistantOperation.article_id == article_id,
                ArticleAssistantOperation.user_id == self.current_user.id,
            )
        )
        operation = result.scalar_one_or_none()
        if operation is None:
            raise AppError(
                status_code=404,
                code="assistant_suggestion_not_found",
                detail="AI 编辑建议不存在或无权访问。",
            )
        return operation

    async def _next_version_no(self, article_id: str) -> int:
        result = await self.session.execute(
            select(func.max(ArticleVersion.version_no)).where(
                ArticleVersion.article_id == article_id
            )
        )
        return int(result.scalar_one_or_none() or 0) + 1


def _serialize_suggestion(operation: ArticleAssistantOperation) -> ArticleAssistantSuggestionRead:
    response = operation.response_json or {}
    return ArticleAssistantSuggestionRead(
        suggestion_id=operation.id,
        article_id=operation.article_id,
        version_id=operation.base_version_id,
        action=operation.action,  # type: ignore[arg-type]
        status=operation.status,  # type: ignore[arg-type]
        original_text=str(response.get("original_text") or ""),
        suggested_text=str(response.get("suggested_text") or ""),
        change_summary=str(response.get("change_summary") or ""),
        patch=response.get("patch") if isinstance(response.get("patch"), dict) else {},
        risk_flags=list(operation.risk_flags_json or []),
        usage=operation.usage_json or {},
    )


def _suggest_text(
    *,
    text: str,
    action: str,
    instruction: str | None,
    tone: str | None,
) -> tuple[str, str]:
    cleaned = " ".join(text.split())
    if action == "shorten":
        return f"{cleaned[: max(24, len(cleaned) // 2)].rstrip()}。", "压缩冗余表达，保留核心观点。"
    if action == "expand":
        return (
            f"{cleaned} 进一步看，这一点的价值在于它能把抽象判断落到具体行动上，"
            "让读者知道下一步应该怎么做。",
            "补充了行动解释和读者收益。",
        )
    if action == "make_title":
        return f"### {cleaned[:32].rstrip('。')}", "根据选中文本提炼小标题。"
    if action == "change_tone":
        tone_label = tone or "更自然"
        return f"用{tone_label}的表达来说，{cleaned}", "根据指定语气重写表达。"
    if action in {"improve_intro", "improve_conclusion"}:
        return (
            f"{cleaned} 这不是一句口号，而是一个可以直接开始实践的切入点。",
            "增强开头或结尾的承接和行动感。",
        )
    if action == "custom" and instruction:
        return f"{cleaned}（已按要求调整：{instruction[:80]}）", "按用户自定义指令生成修改建议。"
    return (
        (
            f"{cleaned} 这句话可以更清晰地表达为："
            "真正重要的不是占有更多信息，而是把信息转化为可执行的行动。"
        ),
        "优化表达清晰度，并保留原始事实和观点。",
    )
