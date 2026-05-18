from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ai-article-creator-api"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "production"] = "local"
    database_url: str = Field(
        "mysql+asyncmy://article_creator:article_creator@localhost:3306/article_creator",
        validation_alias=AliasChoices("DATABASE_URL", "ARTICLE_CREATOR_DATABASE_URL"),
    )
    redis_url: str = Field(
        "redis://localhost:6379/0",
        validation_alias=AliasChoices("REDIS_URL", "ARTICLE_CREATOR_REDIS_URL"),
    )
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    pexels_api_key: str | None = Field(default=None, validation_alias="PEXELS_API_KEY")
    giphy_api_key: str | None = Field(default=None, validation_alias="GIPHY_API_KEY")
    stripe_secret_key: str | None = Field(default=None, validation_alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: str | None = Field(
        default=None, validation_alias="STRIPE_WEBHOOK_SECRET"
    )
    s3_endpoint: str | None = Field(default=None, validation_alias="S3_ENDPOINT")
    s3_access_key_id: str | None = Field(default=None, validation_alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: str | None = Field(default=None, validation_alias="S3_SECRET_ACCESS_KEY")
    s3_bucket: str | None = Field(default=None, validation_alias="S3_BUCKET")
    s3_public_base_url: str | None = Field(default=None, validation_alias="S3_PUBLIC_BASE_URL")
    enable_langsmith: bool = Field(default=False, validation_alias="ENABLE_LANGSMITH")
    langsmith_api_key: str | None = Field(default=None, validation_alias="LANGSMITH_API_KEY")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
