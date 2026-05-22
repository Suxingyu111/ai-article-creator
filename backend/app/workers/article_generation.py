from app.core.config import get_settings
from app.core.db import AsyncSessionLocal
from app.workflows.article_creation.runner import ArticleCreationRunner


async def generate_article_run(ctx: dict, run_id: str) -> None:
    settings = ctx.get("settings") or get_settings()
    sessionmaker = ctx.get("sessionmaker") or AsyncSessionLocal
    async with sessionmaker() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=settings,
            log_sessionmaker=sessionmaker,
        )
        await runner.run(run_id)
