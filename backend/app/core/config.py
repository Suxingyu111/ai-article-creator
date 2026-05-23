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
    deepseek_api_key: str | None = Field(default=None, validation_alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias="DEEPSEEK_BASE_URL",
    )
    deepseek_model_fast: str = Field(
        default="deepseek-v4-flash",
        validation_alias="DEEPSEEK_MODEL_FAST",
    )
    deepseek_model_pro: str = Field(
        default="deepseek-v4-pro",
        validation_alias="DEEPSEEK_MODEL_PRO",
    )
    ai_request_timeout_seconds: int = Field(
        default=120,
        validation_alias="AI_REQUEST_TIMEOUT_SECONDS",
    )
    ai_stream_read_timeout_seconds: int = Field(
        default=300,
        validation_alias="AI_STREAM_READ_TIMEOUT_SECONDS",
    )
    ai_transport_max_retries: int = Field(
        default=1,
        validation_alias="AI_TRANSPORT_MAX_RETRIES",
    )
    ai_semantic_max_retries: int = Field(
        default=2,
        validation_alias="AI_SEMANTIC_MAX_RETRIES",
    )
    article_generation_dispatch_mode: Literal["disabled", "arq", "local"] = Field(
        default="disabled",
        validation_alias="ARTICLE_GENERATION_DISPATCH_MODE",
    )
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_image_model: str = Field(
        default="gemini-2.5-flash-image",
        validation_alias="GEMINI_IMAGE_MODEL",
    )
    pexels_api_key: str | None = Field(default=None, validation_alias="PEXELS_API_KEY")
    pexels_api_base_url: str = Field(
        default="https://api.pexels.com",
        validation_alias="PEXELS_API_BASE_URL",
    )
    image_provider_policy_config: str | None = Field(
        default=None,
        validation_alias="IMAGE_PROVIDER_POLICY_CONFIG",
    )
    image_fallback_policy_config: str | None = Field(
        default=None,
        validation_alias="IMAGE_FALLBACK_POLICY_CONFIG",
    )
    unsplash_access_key: str | None = Field(default=None, validation_alias="UNSPLASH_ACCESS_KEY")
    unsplash_api_base_url: str = Field(
        default="https://api.unsplash.com",
        validation_alias="UNSPLASH_API_BASE_URL",
    )
    unsplash_content_filter: str = Field(default="high", validation_alias="UNSPLASH_CONTENT_FILTER")
    unsplash_download_tracking_enabled: bool = Field(
        default=True,
        validation_alias="UNSPLASH_DOWNLOAD_TRACKING_ENABLED",
    )
    pixabay_api_key: str | None = Field(default=None, validation_alias="PIXABAY_API_KEY")
    pixabay_api_base_url: str = Field(
        default="https://pixabay.com/api/",
        validation_alias="PIXABAY_API_BASE_URL",
    )
    pixabay_safesearch: bool = Field(default=True, validation_alias="PIXABAY_SAFESEARCH")
    openverse_api_base_url: str = Field(
        default="https://api.openverse.org",
        validation_alias="OPENVERSE_API_BASE_URL",
    )
    openverse_client_id: str | None = Field(
        default=None,
        validation_alias="OPENVERSE_CLIENT_ID",
    )
    openverse_client_secret: str | None = Field(
        default=None,
        validation_alias="OPENVERSE_CLIENT_SECRET",
    )
    openverse_allowed_licenses: str = Field(
        default="cc0,by,by-sa,pdm",
        validation_alias="OPENVERSE_ALLOWED_LICENSES",
    )
    openai_image_model: str | None = Field(default=None, validation_alias="OPENAI_IMAGE_MODEL")
    openai_image_quality: str = Field(default="medium", validation_alias="OPENAI_IMAGE_QUALITY")
    openai_image_output_format: str = Field(
        default="png",
        validation_alias="OPENAI_IMAGE_OUTPUT_FORMAT",
    )
    openai_image_moderation: str = Field(
        default="auto",
        validation_alias="OPENAI_IMAGE_MODERATION",
    )
    iconify_api_base_url: str = Field(
        default="https://api.iconify.design",
        validation_alias="ICONIFY_API_BASE_URL",
    )
    bing_image_search_endpoint: str = Field(
        default="https://api.bing.microsoft.com/v7.0/images/search",
        validation_alias="BING_IMAGE_SEARCH_ENDPOINT",
    )
    bing_search_api_key: str | None = Field(default=None, validation_alias="BING_SEARCH_API_KEY")
    mermaid_cli_path: str = Field(default="mmdc", validation_alias="MERMAID_CLI_PATH")
    mermaid_render_timeout_seconds: int = Field(
        default=20,
        validation_alias="MERMAID_RENDER_TIMEOUT_SECONDS",
    )
    mermaid_default_output_format: str = Field(
        default="svg",
        validation_alias="MERMAID_DEFAULT_OUTPUT_FORMAT",
    )
    mermaid_publish_output_format: str = Field(
        default="png",
        validation_alias="MERMAID_PUBLISH_OUTPUT_FORMAT",
    )
    asset_provider_mock_mode: bool = Field(
        default=False,
        validation_alias="ASSET_PROVIDER_MOCK_MODE",
    )
    asset_storage_backend: Literal["local", "tencent_cos"] = Field(
        default="local",
        validation_alias="ASSET_STORAGE_BACKEND",
    )
    max_asset_bytes: int = Field(default=8 * 1024 * 1024, validation_alias="MAX_ASSET_BYTES")
    max_asset_slots_per_article: int = Field(
        default=5,
        validation_alias="MAX_ASSET_SLOTS_PER_ARTICLE",
    )
    asset_generation_max_concurrency: int = Field(
        default=3,
        validation_alias="ASSET_GENERATION_MAX_CONCURRENCY",
    )
    asset_slot_failure_policy: Literal["skip_and_continue"] = Field(
        default="skip_and_continue",
        validation_alias="ASSET_SLOT_FAILURE_POLICY",
    )
    cos_secret_id: str | None = Field(default=None, validation_alias="COS_SECRET_ID")
    cos_secret_key: str | None = Field(default=None, validation_alias="COS_SECRET_KEY")
    cos_region: str | None = Field(default=None, validation_alias="COS_REGION")
    cos_bucket: str | None = Field(default=None, validation_alias="COS_BUCKET")
    cos_public_base_url: str | None = Field(default=None, validation_alias="COS_PUBLIC_BASE_URL")
    cos_asset_prefix: str = Field(default="article-assets", validation_alias="COS_ASSET_PREFIX")
    giphy_api_key: str | None = Field(default=None, validation_alias="GIPHY_API_KEY")
    giphy_api_base_url: str = Field(
        default="https://api.giphy.com/v1",
        validation_alias="GIPHY_API_BASE_URL",
    )
    imgflip_api_base_url: str = Field(
        default="https://api.imgflip.com",
        validation_alias="IMGFLIP_API_BASE_URL",
    )
    imgflip_username: str | None = Field(default=None, validation_alias="IMGFLIP_USERNAME")
    imgflip_password: str | None = Field(default=None, validation_alias="IMGFLIP_PASSWORD")
    local_meme_template_dir: str = Field(
        default="backend/assets/meme-templates",
        validation_alias="LOCAL_MEME_TEMPLATE_DIR",
    )
    asset_quality_gate_enabled: bool = Field(
        default=True,
        validation_alias="ASSET_QUALITY_GATE_ENABLED",
    )
    editorial_intelligence_enabled: bool = Field(
        default=True,
        validation_alias="EDITORIAL_INTELLIGENCE_ENABLED",
    )
    editorial_quality_gate_enabled: bool = Field(
        default=True,
        validation_alias="EDITORIAL_QUALITY_GATE_ENABLED",
    )
    editorial_max_repair_attempts: int = Field(
        default=2,
        validation_alias="EDITORIAL_MAX_REPAIR_ATTEMPTS",
    )
    editorial_claim_check_enabled: bool = Field(
        default=True,
        validation_alias="EDITORIAL_CLAIM_CHECK_ENABLED",
    )
    editorial_vision_check_enabled: bool = Field(
        default=True,
        validation_alias="EDITORIAL_VISION_CHECK_ENABLED",
    )
    editorial_min_final_score: int = Field(
        default=75,
        validation_alias="EDITORIAL_MIN_FINAL_SCORE",
    )
    editorial_prompt_version: str = Field(
        default="v1",
        validation_alias="EDITORIAL_PROMPT_VERSION",
    )
    editorial_eval_mode: Literal["disabled", "sample", "full"] = Field(
        default="disabled",
        validation_alias="EDITORIAL_EVAL_MODE",
    )
    agent_execution_log_enabled: bool = Field(
        default=True,
        validation_alias="AGENT_EXECUTION_LOG_ENABLED",
    )
    agent_execution_log_payload_enabled: bool = Field(
        default=False,
        validation_alias="AGENT_EXECUTION_LOG_PAYLOAD_ENABLED",
    )
    agent_execution_log_prompt_enabled: bool = Field(
        default=False,
        validation_alias="AGENT_EXECUTION_LOG_PROMPT_ENABLED",
    )
    agent_execution_log_max_prompt_bytes: int = Field(
        default=20 * 1024,
        validation_alias="AGENT_EXECUTION_LOG_MAX_PROMPT_BYTES",
    )
    agent_execution_log_max_json_bytes: int = Field(
        default=64 * 1024,
        validation_alias="AGENT_EXECUTION_LOG_MAX_JSON_BYTES",
    )
    agent_metrics_cache_ttl_seconds: int = Field(
        default=3600,
        validation_alias="AGENT_METRICS_CACHE_TTL_SECONDS",
    )
    asset_derivatives_enabled: bool = Field(
        default=False,
        validation_alias="ASSET_DERIVATIVES_ENABLED",
    )
    stripe_secret_key: str | None = Field(default=None, validation_alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: str | None = Field(
        default=None, validation_alias="STRIPE_WEBHOOK_SECRET"
    )
    stripe_price_pro: str | None = Field(default=None, validation_alias="STRIPE_PRICE_PRO")
    stripe_price_premium: str | None = Field(
        default=None, validation_alias="STRIPE_PRICE_PREMIUM"
    )
    stripe_price_vip_monthly: str | None = Field(
        default=None,
        validation_alias="STRIPE_PRICE_VIP_MONTHLY",
    )
    stripe_price_vip_yearly: str | None = Field(
        default=None,
        validation_alias="STRIPE_PRICE_VIP_YEARLY",
    )
    stripe_price_vip_lifetime: str | None = Field(
        default=None,
        validation_alias="STRIPE_PRICE_VIP_LIFETIME",
    )
    billing_return_url: str = Field(
        default="http://localhost:5173/billing",
        validation_alias="BILLING_RETURN_URL",
    )
    stripe_success_url: str | None = Field(default=None, validation_alias="STRIPE_SUCCESS_URL")
    stripe_cancel_url: str | None = Field(default=None, validation_alias="STRIPE_CANCEL_URL")
    stripe_customer_portal_return_url: str | None = Field(
        default=None,
        validation_alias="STRIPE_CUSTOMER_PORTAL_RETURN_URL",
    )
    billing_order_no_prefix: str = Field(default="AIAC", validation_alias="BILLING_ORDER_NO_PREFIX")
    billing_checkout_reuse_minutes: int = Field(
        default=30,
        validation_alias="BILLING_CHECKOUT_REUSE_MINUTES",
    )
    billing_success_poll_max_seconds: int = Field(
        default=30,
        validation_alias="BILLING_SUCCESS_POLL_MAX_SECONDS",
    )
    free_article_generation_limit: int = Field(
        default=5,
        validation_alias="FREE_ARTICLE_GENERATION_LIMIT",
    )
    free_stock_search_limit: int = Field(default=20, validation_alias="FREE_STOCK_SEARCH_LIMIT")
    free_allowed_image_providers: str = Field(
        default="svg,mermaid,iconify,openverse,pexels",
        validation_alias="FREE_ALLOWED_IMAGE_PROVIDERS",
    )
    vip_allowed_image_providers: str = Field(
        default=(
            "pexels,unsplash,pixabay,openverse,nano_banana,openai_image,mermaid,iconify,"
            "local_meme_template,imgflip,giphy,bing_meme,svg"
        ),
        validation_alias="VIP_ALLOWED_IMAGE_PROVIDERS",
    )
    vip_max_concurrent_runs: int = Field(default=3, validation_alias="VIP_MAX_CONCURRENT_RUNS")
    vip_max_asset_slots_per_article: int = Field(
        default=13,
        validation_alias="VIP_MAX_ASSET_SLOTS_PER_ARTICLE",
    )
    admin_membership_bypass_enabled: bool = Field(
        default=False,
        validation_alias="ADMIN_MEMBERSHIP_BYPASS_ENABLED",
    )
    s3_endpoint: str | None = Field(default=None, validation_alias="S3_ENDPOINT")
    s3_access_key_id: str | None = Field(default=None, validation_alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: str | None = Field(default=None, validation_alias="S3_SECRET_ACCESS_KEY")
    s3_bucket: str | None = Field(default=None, validation_alias="S3_BUCKET")
    s3_public_base_url: str | None = Field(default=None, validation_alias="S3_PUBLIC_BASE_URL")
    generated_assets_dir: str = Field(
        default="generated-assets",
        validation_alias="GENERATED_ASSETS_DIR",
    )
    generated_assets_url_path: str = Field(
        default="/generated-assets",
        validation_alias="GENERATED_ASSETS_URL_PATH",
    )
    asset_download_timeout_seconds: int = Field(
        default=30,
        validation_alias="ASSET_DOWNLOAD_TIMEOUT_SECONDS",
    )
    enable_langsmith: bool = Field(default=False, validation_alias="ENABLE_LANGSMITH")
    langsmith_api_key: str | None = Field(default=None, validation_alias="LANGSMITH_API_KEY")
    session_cookie_name: str = Field(default="aiac_session", validation_alias="SESSION_COOKIE_NAME")
    csrf_cookie_name: str = Field(default="aiac_csrf", validation_alias="CSRF_COOKIE_NAME")
    cookie_secure: bool = Field(default=False, validation_alias="COOKIE_SECURE")
    session_idle_minutes: int = Field(default=120, validation_alias="SESSION_IDLE_MINUTES")
    session_absolute_hours: int = Field(default=336, validation_alias="SESSION_ABSOLUTE_HOURS")
    admin_session_absolute_hours: int = Field(
        default=8,
        validation_alias="ADMIN_SESSION_ABSOLUTE_HOURS",
    )
    bootstrap_admin_email: str | None = Field(
        default="admin@example.com",
        validation_alias="BOOTSTRAP_ADMIN_EMAIL",
    )
    cors_origins: str = Field(
        default=(
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:5174,http://127.0.0.1:5174"
        ),
        validation_alias="CORS_ORIGINS",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
