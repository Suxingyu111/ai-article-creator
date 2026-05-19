from fastapi import APIRouter

from app.api.routes import admin, article_runs, articles, auth, health

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(articles.router, prefix="/articles", tags=["articles"])
api_router.include_router(article_runs.router, prefix="/articles/runs", tags=["article-runs"])
