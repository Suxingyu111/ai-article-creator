import asyncio
import time
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.ai.schemas import AssetPlacementResult, VisualAssetPlan, VisualSlotPlan
from app.core.config import Settings
from app.core.identifiers import new_prefixed_id
from app.models import Base
from app.models.articles import Article, ArticleRun
from app.models.enums import ArticleStatus, RunStatus, UserRole, UserStatus
from app.models.users import User
from app.services.images.base import ImageServiceContext
from app.services.images.orchestrator import VisualAssetOrchestrator


class _CollectingEvents:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def publish(self, *, run_id: str, event: str, data: dict[str, Any]):
        self.events.append((event, data))
        return None


def _slot(index: int) -> VisualSlotPlan:
    return VisualSlotPlan(
        slot_id=f"slot_{index}",
        section_id=f"section_{index}",
        target_block_id=f"section_{index}_p1",
        paragraph_index=index,
        anchor_hash=f"hash_{index}",
        paragraph_excerpt=f"第 {index} 段内容",
        visual_intent=f"展示第 {index} 段",
        visual_type="concept_svg",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[f"第 {index} 段"],
        generation_prompt=f"第 {index} 段配图",
        alt_text=f"第 {index} 段配图",
        caption=f"第 {index} 段配图说明",
        provider_preference=["svg"],
        priority=index,
    )


@pytest.mark.asyncio
async def test_visual_asset_orchestrator_generates_slots_with_bounded_parallelism(monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")
    async with testing_session() as session:
        user = User(
            id=user_id,
            email="parallel@example.com",
            password_hash="test",
            display_name="并发测试",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="并发配图",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.generating_assets.value,
            input_json={"topic": "并发配图"},
            state_json={},
        )
        session.add_all([user, article, run])
        await session.commit()

    current = 0
    max_seen = 0
    lock = asyncio.Lock()

    async def fake_context(self, *, run: ArticleRun, article: Article) -> ImageServiceContext:
        return ImageServiceContext(
            run_id=run.id,
            article_id=article.id,
            user_id=run.user_id,
            target_platform="wechat_longform",
            user_plan="free",
            entitlements={"svg"},
            quota_snapshot={},
        )

    async def fake_generate_slot(
        self,
        *,
        run: ArticleRun,
        article: Article,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
        used_source_urls: set[str],
        source_lock: asyncio.Lock,
    ):
        nonlocal current, max_seen
        async with lock:
            current += 1
            max_seen = max(max_seen, current)
        await asyncio.sleep(0.15)
        async with lock:
            current -= 1
        result = {
            "slot_id": slot.slot_id,
            "asset_id": f"asset_{slot.slot_id}",
            "provider": "svg",
            "asset_type": "concept_svg",
            "storage_url": f"/generated-assets/{slot.slot_id}.svg",
            "alt_text": slot.alt_text,
            "caption": slot.caption,
        }
        placement = AssetPlacementResult(
            slot_id=slot.slot_id,
            asset_id=result["asset_id"],
            section_id=slot.section_id,
            target_block_id=slot.target_block_id,
            paragraph_index=slot.paragraph_index,
            anchor_hash=slot.anchor_hash,
            insert_after_block_id=slot.target_block_id,
            markdown=f"![{slot.alt_text}]({result['storage_url']})",
            placement_reason="parallel test",
            match_score=90,
        )
        return result, placement, f"https://example.com/{slot.slot_id}.svg"

    monkeypatch.setattr(VisualAssetOrchestrator, "_context_for_run", fake_context)
    monkeypatch.setattr(VisualAssetOrchestrator, "_generate_slot", fake_generate_slot)

    async with testing_session() as session:
        run = await session.get(ArticleRun, run_id)
        article = await session.get(Article, article_id)
        events = _CollectingEvents()
        orchestrator = VisualAssetOrchestrator(
            session=session,
            settings=Settings(
                environment="test",
                asset_generation_max_concurrency=2,
                max_asset_slots_per_article=4,
            ),
            events=events,
        )
        started_at = time.perf_counter()
        results, placements = await orchestrator.generate_assets(
            run=run,
            article=article,
            asset_plan=VisualAssetPlan(slots=[_slot(index) for index in range(1, 5)]),
        )
        duration = time.perf_counter() - started_at

    assert len(results) == 4
    assert len(placements) == 4
    assert max_seen == 2
    assert duration < 0.5
    assert ("asset.parallel.started", {"slot_count": 4, "concurrency_limit": 2}) in events.events
    assert events.events[-1][0] == "asset.all_completed"

    await engine.dispose()
