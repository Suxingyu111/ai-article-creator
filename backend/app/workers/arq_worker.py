from app.core.config import get_settings


class WorkerSettings:
    settings = get_settings()
    redis_settings = settings.redis_url
    functions: list = []
