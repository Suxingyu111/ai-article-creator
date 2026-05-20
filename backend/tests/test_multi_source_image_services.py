import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.ai.schemas import VisualSlotPlan
from app.core.config import Settings
from app.core.identifiers import new_prefixed_id
from app.models import Base
from app.models.articles import Article, ArticleRun
from app.models.assets import Asset
from app.models.enums import ArticleStatus, RunStatus, UserRole, UserStatus
from app.models.events import RunEvent
from app.models.users import User
from app.services.asset_selection import AssetSelector
from app.services.images.base import ImageServiceContext
from app.services.images.providers import IconifyIconService, PexelsImageSearchService
from app.services.images.registry import build_default_image_service_registry
from app.services.images.storage import LocalAssetStorageService, TencentCosAssetStorageService
from app.services.images.strategy import ImageServiceStrategy
from app.workflows.article_creation.runner import ArticleCreationRunner


def _slot(
    *,
    slot_id: str,
    visual_type: str,
    provider_preference: list[str],
    excerpt: str,
    intent: str,
    tags: list[str] | None = None,
) -> VisualSlotPlan:
    return VisualSlotPlan(
        slot_id=slot_id,
        section_id=f"section_{slot_id}",
        target_block_id=f"section_{slot_id}_p1",
        paragraph_index=1,
        anchor_hash=f"hash_{slot_id}",
        paragraph_excerpt=excerpt,
        visual_intent=intent,
        visual_type=visual_type,
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[intent],
        generation_prompt=f"{excerpt}。{intent}",
        negative_prompt="watermark, logo, unrelated",
        alt_text=f"{intent}配图",
        caption=f"{intent}说明图",
        provider_preference=provider_preference,
        aspect_ratio="16:9",
        must_include=[],
        must_avoid=["watermark"],
        match_threshold=70,
        priority=1,
        intent_tags=tags or [],
    )


def _context() -> ImageServiceContext:
    return ImageServiceContext(
        run_id="run_multi_source",
        article_id="article_multi_source",
        user_id="user_multi_source",
        target_platform="wechat_longform",
        user_plan="premium",
        entitlements={
            "pexels_search",
            "nano_banana",
            "ai_image_generation",
            "mermaid",
            "iconify",
            "meme_search",
            "svg",
        },
        quota_snapshot={"ai_image_generation": 10, "stock_search": 100, "meme_search": 20},
    )


def test_image_service_strategy_selects_provider_by_visual_type() -> None:
    settings = Settings(environment="test", asset_provider_mock_mode=True)
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)
    context = _context()

    cases = [
        (
            _slot(
                slot_id="photo",
                visual_type="real_photo",
                provider_preference=["pexels", "svg"],
                excerpt="深圳湾公园和腾讯滨海大厦共同展示城市科技与自然。",
                intent="展示深圳城市真实场景",
            ),
            "pexels",
        ),
        (
            _slot(
                slot_id="image",
                visual_type="generated_image",
                provider_preference=["nano_banana", "svg"],
                excerpt="文章需要一张原创封面表达 AI 创作平台的未来感。",
                intent="生成原创科技封面插画",
            ),
            "nano_banana",
        ),
        (
            _slot(
                slot_id="diagram",
                visual_type="diagram",
                provider_preference=["mermaid", "svg"],
                excerpt="用户输入选题后，系统依次完成规划、素材生成、COS 上传和正文插入。",
                intent="展示 AI 配图生成流程",
            ),
            "mermaid",
        ),
        (
            _slot(
                slot_id="icon",
                visual_type="icon",
                provider_preference=["iconify", "svg"],
                excerpt="这一节列出效率、质量和可追踪性三个优势。",
                intent="用图标展示三个核心优势",
            ),
            "iconify",
        ),
        (
            _slot(
                slot_id="meme",
                visual_type="humor_meme",
                provider_preference=["bing_meme", "nano_banana"],
                excerpt="看到图库图片完全跑题时，创作者会露出无奈表情。",
                intent="用轻松表情包表达图片跑题的无奈",
                tags=["humor", "meme"],
            ),
            "bing_meme",
        ),
        (
            _slot(
                slot_id="svg",
                visual_type="concept_svg",
                provider_preference=["svg"],
                excerpt="抽象方法论需要展示输入、整理、行动三步关系。",
                intent="展示从输入到行动的概念关系",
            ),
            "svg",
        ),
    ]

    for slot, expected_provider in cases:
        decision = strategy.decide(slot=slot, context=context)

        assert decision.selected_provider == expected_provider
        assert decision.fallback_chain[0] == expected_provider
        assert "svg" in decision.fallback_chain or expected_provider == "bing_meme"


def test_image_service_strategy_respects_quota_and_mermaid_availability() -> None:
    context = ImageServiceContext(
        run_id="run_strategy_guard",
        article_id="article_strategy_guard",
        user_id="user_strategy_guard",
        target_platform="wechat_longform",
        user_plan="pro",
        entitlements={"nano_banana", "ai_image_generation", "mermaid", "svg"},
        quota_snapshot={"ai_image_generation": 0},
    )
    settings = Settings(
        environment="test",
        asset_provider_mock_mode=False,
        gemini_api_key="test-gemini-key",
        mermaid_cli_path="/missing/mmdc",
    )
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)

    image_decision = strategy.decide(
        slot=_slot(
            slot_id="image_quota",
            visual_type="generated_image",
            provider_preference=["nano_banana", "svg"],
            excerpt="原创封面需要表达 AI 图文创作平台的未来感。",
            intent="原创科技封面插画",
        ),
        context=context,
    )
    diagram_decision = strategy.decide(
        slot=_slot(
            slot_id="diagram_cli",
            visual_type="diagram",
            provider_preference=["mermaid", "svg"],
            excerpt="系统会完成规划、素材生成、COS 上传和正文插入。",
            intent="AI 配图生成流程",
        ),
        context=context,
    )

    assert image_decision.selected_provider == "svg"
    assert {"provider": "nano_banana", "reason": "ai_image_generation_quota_exhausted"} in (
        image_decision.skipped_providers
    )
    assert diagram_decision.selected_provider == "svg"
    assert {"provider": "mermaid", "reason": "MERMAID_CLI_unavailable"} in (
        diagram_decision.skipped_providers
    )


@pytest.mark.asyncio
async def test_all_image_services_generate_related_assets_and_store_locally(
    tmp_path: Path,
) -> None:
    settings = Settings(
        environment="test",
        asset_provider_mock_mode=True,
        generated_assets_dir=str(tmp_path),
        generated_assets_url_path="/generated-assets",
    )
    registry = build_default_image_service_registry(settings=settings)
    strategy = ImageServiceStrategy(settings=settings, registry=registry)
    storage = LocalAssetStorageService(settings=settings)
    selector = AssetSelector()
    context = _context()
    slots = [
        _slot(
            slot_id="photo",
            visual_type="real_photo",
            provider_preference=["pexels", "svg"],
            excerpt="深圳湾公园和腾讯滨海大厦展示城市科技与自然。",
            intent="深圳城市真实场景",
        ),
        _slot(
            slot_id="image",
            visual_type="generated_image",
            provider_preference=["nano_banana", "svg"],
            excerpt="原创封面需要表达 AI 图文创作平台的未来感。",
            intent="原创科技封面插画",
        ),
        _slot(
            slot_id="diagram",
            visual_type="diagram",
            provider_preference=["mermaid", "svg"],
            excerpt="系统会完成规划、素材生成、COS 上传和正文插入。",
            intent="AI 配图生成流程",
        ),
        _slot(
            slot_id="icon",
            visual_type="icon",
            provider_preference=["iconify", "svg"],
            excerpt="效率、质量、可追踪性是系统的三个核心优势。",
            intent="三个核心优势图标",
        ),
        _slot(
            slot_id="meme",
            visual_type="humor_meme",
            provider_preference=["bing_meme", "nano_banana"],
            excerpt="图库图片跑题时，创作者会露出无奈表情。",
            intent="图片跑题的无奈表情包",
            tags=["humor", "meme"],
        ),
        _slot(
            slot_id="svg",
            visual_type="concept_svg",
            provider_preference=["svg"],
            excerpt="抽象方法论需要展示输入、整理、行动三步关系。",
            intent="输入整理行动概念关系",
        ),
    ]

    stored_by_provider: dict[str, str] = {}
    for slot in slots:
        decision = strategy.decide(slot=slot, context=context)
        service = registry.get(decision.selected_provider)
        candidates = await service.collect_candidates(slot=slot, context=context)
        selected = selector.select_best(slot=slot, candidates=candidates)
        payload = await service.generate_payload(slot=slot, selected=selected, context=context)
        stored = await storage.store_payload(
            payload=payload,
            context=context,
            slot=slot,
            asset_id=f"asset_{slot.slot_id}",
        )

        stored_by_provider[payload.provider] = stored.storage_url
        assert slot.visual_intent in payload.metadata["visual_intent"]
        assert stored.storage_url.startswith("/generated-assets/run_multi_source/")
        assert (tmp_path / "run_multi_source").joinpath(
            Path(stored.storage_url).name
        ).exists()

    assert set(stored_by_provider) == {
        "pexels",
        "nano_banana",
        "mermaid",
        "iconify",
        "bing_meme",
        "svg",
    }


@pytest.mark.asyncio
async def test_iconify_generates_semantic_icon_card_from_remote_svg() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            return httpx.Response(
                200,
                json={
                    "icons": ["lucide:sparkles"],
                    "collections": {
                        "lucide": {
                            "name": "Lucide",
                            "license": {
                                "title": "ISC",
                                "spdx": "ISC",
                                "url": "https://github.com/lucide-icons/lucide/blob/main/LICENSE",
                            },
                        }
                    },
                },
            )
        if request.url.path == "/lucide/sparkles.svg":
            return httpx.Response(
                200,
                text=(
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                    '<path d="M12 2l2 7 7 3-7 3-2 7-2-7-7-3 7-3z"/>'
                    "</svg>"
                ),
                headers={"content-type": "image/svg+xml"},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = IconifyIconService(
            settings=Settings(environment="test", asset_provider_mock_mode=False),
            http_client=client,
        )
        slot = _slot(
            slot_id="icon_card",
            visual_type="icon",
            provider_preference=["iconify", "svg"],
            excerpt="效率、质量、可追踪性是系统的三个核心优势。",
            intent="三个核心优势图标",
        )
        candidates = await service.collect_candidates(slot=slot, context=_context())
        selected = AssetSelector().select_best(slot=slot, candidates=candidates)
        payload = await service.generate_payload(slot=slot, selected=selected, context=_context())

    content = payload.content.decode("utf-8")
    assert payload.asset_type == "icon"
    assert payload.content_type == "image/svg+xml"
    assert "三个核心优势图标" in content
    assert "效率、质量、可追踪性" in content
    assert "lucide:sparkles" in payload.metadata["icon_id"]
    assert payload.metadata["card_template"] == "semantic_icon_card"


@pytest.mark.asyncio
async def test_external_image_download_rejects_non_image_content_type() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/search":
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": "photo_1",
                            "url": "https://www.pexels.com/photo/photo-1/",
                            "src": {"large": "https://images.example.test/photo-1.jpg"},
                            "alt": "深圳城市真实场景",
                            "photographer": "Tester",
                            "photographer_url": "https://www.pexels.com/tester/",
                            "width": 1200,
                            "height": 800,
                        }
                    ]
                },
            )
        if request.url.host == "images.example.test":
            return httpx.Response(
                200,
                text="<html>not an image</html>",
                headers={"content-type": "text/html"},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = PexelsImageSearchService(
            settings=Settings(
                environment="test",
                asset_provider_mock_mode=False,
                pexels_api_key="test-pexels-key",
            ),
            http_client=client,
        )
        slot = _slot(
            slot_id="photo_mime",
            visual_type="real_photo",
            provider_preference=["pexels", "svg"],
            excerpt="深圳湾公园和腾讯滨海大厦展示城市科技与自然。",
            intent="深圳城市真实场景",
        )
        candidates = await service.collect_candidates(slot=slot, context=_context())
        selected = AssetSelector().select_best(slot=slot, candidates=candidates)

        with pytest.raises(ValueError, match="asset_content_type_unsupported"):
            await service.generate_payload(slot=slot, selected=selected, context=_context())


@pytest.mark.asyncio
async def test_tencent_cos_storage_builds_auditable_key_and_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    put_calls: list[dict[str, object]] = []
    fake_module = ModuleType("qcloud_cos")

    class FakeCosConfig:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    class FakeCosS3Client:
        def __init__(self, config: FakeCosConfig) -> None:
            self.config = config

        def put_object(self, **kwargs: object) -> None:
            put_calls.append(kwargs)

    fake_module.CosConfig = FakeCosConfig
    fake_module.CosS3Client = FakeCosS3Client
    monkeypatch.setitem(sys.modules, "qcloud_cos", fake_module)

    settings = Settings(
        environment="test",
        asset_storage_backend="tencent_cos",
        cos_secret_id="secret-id",
        cos_secret_key="secret-key",
        cos_region="ap-guangzhou",
        cos_bucket="article-assets-bucket",
        cos_public_base_url="https://cdn.example.com/assets",
        cos_asset_prefix="article-assets",
    )
    payload = SimplePayloadFactory.svg(
        provider="mermaid",
        asset_type="diagram",
        metadata={"visual_intent": "AI 配图生成流程"},
    )
    slot = _slot(
        slot_id="diagram",
        visual_type="diagram",
        provider_preference=["mermaid", "svg"],
        excerpt="系统会完成规划、素材生成、COS 上传和正文插入。",
        intent="AI 配图生成流程",
    )

    stored = await TencentCosAssetStorageService(settings=settings).store_payload(
        payload=payload,
        context=_context(),
        slot=slot,
        asset_id="asset_diagram",
    )

    assert stored.storage_backend == "tencent_cos"
    assert stored.storage_key.endswith(
        "/users/user_multi_source/articles/article_multi_source/runs/run_multi_source/"
        "slots/diagram/mermaid-asset_diagram.svg"
    )
    assert stored.storage_url == f"https://cdn.example.com/assets/{stored.storage_key}"
    assert stored.metadata["bucket"] == "article-assets-bucket"
    assert put_calls[0]["CacheControl"] == "public, max-age=31536000, immutable"
    assert put_calls[0]["ContentType"] == "image/svg+xml"


@pytest.mark.asyncio
async def test_runner_generates_all_provider_assets_with_paragraph_placements(
    tmp_path: Path,
) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")
    async with sessionmaker() as session:
        user = User(
            id=user_id,
            email="multi-source@example.com",
            password_hash="test",
            display_name="多来源测试用户",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="多来源智能配图",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.generating_assets.value,
            input_json={
                "topic": article.topic,
                "target_platform": "wechat_longform",
                "visual_preference": [
                    "pexels",
                    "nano_banana",
                    "mermaid",
                    "iconify",
                    "bing_meme",
                    "svg",
                ],
            },
            state_json={},
        )
        session.add_all([user, article, run])
        await session.commit()

    slots = [
        _slot(
            slot_id="photo",
            visual_type="real_photo",
            provider_preference=["pexels", "svg"],
            excerpt="深圳湾公园和腾讯滨海大厦展示城市科技与自然。",
            intent="深圳城市真实场景",
        ),
        _slot(
            slot_id="image",
            visual_type="generated_image",
            provider_preference=["nano_banana", "svg"],
            excerpt="原创封面需要表达 AI 图文创作平台的未来感。",
            intent="原创科技封面插画",
        ),
        _slot(
            slot_id="diagram",
            visual_type="diagram",
            provider_preference=["mermaid", "svg"],
            excerpt="系统会完成规划、素材生成、COS 上传和正文插入。",
            intent="AI 配图生成流程",
        ),
        _slot(
            slot_id="icon",
            visual_type="icon",
            provider_preference=["iconify", "svg"],
            excerpt="效率、质量、可追踪性是系统的三个核心优势。",
            intent="三个核心优势图标",
        ),
        _slot(
            slot_id="meme",
            visual_type="humor_meme",
            provider_preference=["bing_meme", "nano_banana"],
            excerpt="图库图片跑题时，创作者会露出无奈表情。",
            intent="图片跑题的无奈表情包",
            tags=["humor", "meme"],
        ),
        _slot(
            slot_id="svg",
            visual_type="concept_svg",
            provider_preference=["svg"],
            excerpt="抽象方法论需要展示输入、整理、行动三步关系。",
            intent="输入整理行动概念关系",
        ),
    ]

    async with sessionmaker() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(
                environment="test",
                asset_provider_mock_mode=True,
                max_asset_slots_per_article=6,
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
        )
        run = await session.get(ArticleRun, run_id)
        article = await session.get(Article, article_id)
        assert run is not None
        assert article is not None
        results, placements = await runner._generate_assets(  # noqa: SLF001
            run,
            article,
            asset_plan=type("Plan", (), {"slots": slots})(),
        )
        await session.commit()

    async with sessionmaker() as session:
        assets = (
            await session.execute(select(Asset).where(Asset.run_id == run_id))
        ).scalars().all()
        event_names = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )

    await engine.dispose()

    assert {asset.provider for asset in assets} == {
        "pexels",
        "nano_banana",
        "mermaid",
        "iconify",
        "bing_meme",
        "svg",
    }
    assert len(results) == 6
    assert len(placements) == 6
    assert all(placement.insert_after_block_id.endswith("_p1") for placement in placements)
    assert all(isinstance(asset.metadata_json.get("slot"), dict) for asset in assets)
    assert all(isinstance(asset.metadata_json.get("strategy"), dict) for asset in assets)
    assert all(isinstance(asset.metadata_json.get("candidate"), dict) for asset in assets)
    assert all(isinstance(asset.metadata_json.get("provider"), dict) for asset in assets)
    assert all(isinstance(asset.metadata_json.get("storage"), dict) for asset in assets)
    assert all(isinstance(asset.metadata_json.get("safety"), dict) for asset in assets)
    assert {asset.metadata_json["slot"]["target_block_id"] for asset in assets} == {
        f"section_{slot.slot_id}_p1" for slot in slots
    }
    assert "asset.strategy.decided" in event_names
    assert "asset.storage.completed" in event_names


class SimplePayloadFactory:
    @staticmethod
    def svg(*, provider: str, asset_type: str, metadata: dict[str, object]):
        from app.services.images.base import GeneratedAssetPayload

        return GeneratedAssetPayload(
            provider=provider,
            asset_type=asset_type,
            content=b"<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>",
            content_type="image/svg+xml",
            extension=".svg",
            source_url=None,
            author_name=None,
            author_url=None,
            metadata=metadata,
        )
