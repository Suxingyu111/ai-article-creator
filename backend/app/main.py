from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError, app_error_handler
from app.services.asset_generation import resolve_generated_assets_dir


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
    cors_origins = [
        origin.strip()
        for origin in settings.cors_origins.split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    generated_assets_dir = resolve_generated_assets_dir(settings)
    generated_assets_dir.mkdir(parents=True, exist_ok=True)
    app.mount(
        settings.generated_assets_url_path,
        StaticFiles(directory=str(generated_assets_dir), check_dir=False),
        name="generated_assets",
    )
    app.include_router(api_router, prefix="/api")
    return app


app = create_app()
