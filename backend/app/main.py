from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError, app_error_handler


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AI 图文创作平台 API",
        version=settings.app_version,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    app.add_exception_handler(AppError, app_error_handler)
    app.include_router(api_router, prefix="/api")
    return app


app = create_app()
