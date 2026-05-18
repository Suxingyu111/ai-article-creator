from fastapi import APIRouter

from app.api.routes import article_runs, health

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(article_runs.router, prefix="/articles/runs", tags=["article-runs"])
