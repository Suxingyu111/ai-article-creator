from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.models import Base
from app.workflows.article_creation.agents import build_default_agent_registry
from app.workflows.article_creation.orchestrator import ArticleCreationOrchestrator
from app.workflows.article_creation.runner import ArticleCreationRunner


def test_default_article_agent_registry_contains_five_main_agents() -> None:
    registry = build_default_agent_registry()

    assert registry.names() == [
        "title_agent",
        "outline_agent",
        "body_agent",
        "asset_analysis_agent",
        "asset_generation_agent",
    ]
    assert registry.get("title_agent").name == "title_agent"
    assert registry.get("asset_generation_agent").node_name == "asset_generation_agent"


async def test_article_creation_runner_delegates_to_orchestrator(tmp_path) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    async with testing_session() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(
                environment="test",
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
            log_sessionmaker=testing_session,
        )

        assert isinstance(runner.orchestrator, ArticleCreationOrchestrator)
        assert runner.orchestrator.registry.names() == [
            "title_agent",
            "outline_agent",
            "body_agent",
            "asset_analysis_agent",
            "asset_generation_agent",
        ]

    await engine.dispose()
