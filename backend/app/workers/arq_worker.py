from arq.connections import RedisSettings

from app.core.config import get_settings
from app.workers.article_generation import generate_article_run


class WorkerSettings:
    settings = get_settings()
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions = [generate_article_run]
    ctx = {"settings": settings}
    job_timeout = 900
