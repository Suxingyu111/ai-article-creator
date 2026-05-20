from pathlib import Path

import httpx
import pytest

from app.ai.schemas import AssetSlot
from app.core.config import Settings
from app.services.asset_generation import AssetGenerator


@pytest.mark.asyncio
async def test_pexels_asset_generator_downloads_selected_photo(tmp_path: Path) -> None:
    image_bytes = b"fake-jpeg-bytes"
    seen_requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        if request.url.host == "api.pexels.test":
            assert request.headers["Authorization"] == "pexels_test_key"
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 42,
                            "url": "https://www.pexels.com/photo/example-42/",
                            "photographer": "Test Photographer",
                            "photographer_url": "https://www.pexels.com/@test",
                            "src": {
                                "large": "https://images.pexels.test/photo-42.jpg",
                            },
                            "alt": "A focused creator organizing ideas",
                        }
                    ]
                },
            )
        if request.url.host == "images.pexels.test":
            return httpx.Response(200, content=image_bytes, headers={"content-type": "image/jpeg"})
        raise AssertionError(f"Unexpected request: {request.url}")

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
        result = await generator.generate(
            run_id="run_123",
            slot=AssetSlot(
                id="asset_slot_1",
                section_id="section_1",
                insert_after_heading="第一节",
                intent="展示创作者整理知识的真实场景",
                provider="pexels",
                query="creator organizing knowledge",
                alt_text="创作者整理知识卡片",
                caption="真实素材让知识管理场景更可感。",
                priority=1,
            ),
        )

    assert result.provider == "pexels"
    assert result.asset_type == "image"
    assert result.storage_url == "/generated-assets/run_123/asset_slot_1.jpg"
    assert (tmp_path / "run_123" / "asset_slot_1.jpg").read_bytes() == image_bytes
    assert result.source_url == "https://www.pexels.com/photo/example-42/"
    assert result.metadata["photographer"] == "Test Photographer"
    assert any(request.url.path == "/v1/search" for request in seen_requests)


@pytest.mark.asyncio
async def test_asset_generator_writes_svg_fallback_when_pexels_is_not_configured(
    tmp_path: Path,
) -> None:
    generator = AssetGenerator(
        settings=Settings(
            environment="test",
            pexels_api_key=None,
            generated_assets_dir=str(tmp_path),
            generated_assets_url_path="/generated-assets",
        )
    )

    result = await generator.generate(
        run_id="run_123",
        slot=AssetSlot(
            id="asset_slot_1",
            section_id="section_1",
            insert_after_heading="第一节",
            intent="展示知识管理从混乱到清晰的变化",
            provider="pexels",
            query="AI knowledge management",
            alt_text="AI 帮助个人知识管理形成清晰行动闭环",
            caption="AI 让知识管理从信息堆积转向行动闭环。",
            priority=1,
        ),
    )

    svg_path = tmp_path / "run_123" / "asset_slot_1.svg"
    svg_content = svg_path.read_text(encoding="utf-8")
    assert result.provider == "svg"
    assert result.asset_type == "svg"
    assert result.storage_url == "/generated-assets/run_123/asset_slot_1.svg"
    assert result.metadata["persistence_status"] == "local_generated_svg"
    assert "<svg" in svg_content
    assert "<script" not in svg_content
