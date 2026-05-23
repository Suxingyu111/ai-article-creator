# AI 图文创作平台后端

这是根据 `docs/design/ai-article-creator-platform-design.md` 初始化的 FastAPI 后端项目。

## 当前范围

- FastAPI 应用入口、路由聚合和统一错误响应。
- SQLAlchemy 2.x 异步数据模型，覆盖用户、文章、创作任务、素材、会员配额、Stripe 事件和智能体日志。
- Alembic 迁移配置与首个数据库 schema 迁移。
- 创作任务基础 API：创建、详情、取消、标题恢复、大纲恢复和 SSE 事件回放。
- arq worker 配置入口，后续用于承载 LangGraph 创作任务。
- pytest 异步测试，使用 SQLite 内存库验证 API 行为。

## 本地开发

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
```

启动 API：

```bash
.venv/bin/python -m uvicorn app.main:app --reload
```

默认数据库连接来自 `DATABASE_URL`，生产和联调环境建议使用 MySQL 8。测试环境通过依赖覆盖使用 SQLite 内存库。

MySQL 8 默认认证插件通常为 `caching_sha2_password`，`asyncmy` 在该认证分支需要
`cryptography` 才能完成密码加密；该依赖已纳入后端运行依赖。拉取新代码后请重新执行
`.venv/bin/python -m pip install -e ".[dev]"`。

## 配置方式

后端配置模板在 `backend/.env.example`。本地开发时复制一份为 `.env`，只在 `.env` 中填写真实密钥：

```bash
cp .env.example .env
```

不要把 `.env` 提交到 Git。`.env.example` 只保留变量名、默认值和空占位，供开发、联调和部署参考。

## 必须优先确认的配置

| 场景 | 变量 | 怎么配置 |
| --- | --- | --- |
| 数据库 | `DATABASE_URL` | 本地默认 `mysql+asyncmy://article_creator:article_creator@localhost:3306/article_creator`；如果 MySQL 地址、账号、密码或库名不同，需要改成你的实际连接串。部署平台占用该变量名时，也可以用兼容别名 `ARTICLE_CREATOR_DATABASE_URL`。 |
| Redis | `REDIS_URL` | 本地默认 `redis://localhost:6379/0`；使用 arq worker 或缓存能力时必须指向可用 Redis。部署平台占用该变量名时，也可以用兼容别名 `ARTICLE_CREATOR_REDIS_URL`。 |
| 任务执行 | `ARTICLE_GENERATION_DISPATCH_MODE` | 本地无 worker 时用 `local` 或 `disabled`；正式异步队列用 `arq` 并启动 worker。 |
| 跨域 | `CORS_ORIGINS` | 填允许访问后端的前端域名，多个地址用英文逗号分隔。生产必须改成真实前端域名。 |
| 管理员初始化 | `BOOTSTRAP_ADMIN_EMAIL` | 本地默认 `admin@example.com`；生产建议改成你的管理员邮箱，或按部署策略关闭初始化入口。 |

## AI 生成配置

| 场景 | 变量 | 怎么配置 |
| --- | --- | --- |
| DeepSeek 文本生成 | `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL_FAST`、`DEEPSEEK_MODEL_PRO` | 要真实生成文章时至少填写 `DEEPSEEK_API_KEY`；base URL 默认 `https://api.deepseek.com`。 |
| OpenAI 兼容能力 | `OPENAI_API_KEY` | OpenAI Images 或后续 OpenAI 文本能力需要填写。 |
| 超时和重试 | `AI_REQUEST_TIMEOUT_SECONDS`、`AI_STREAM_READ_TIMEOUT_SECONDS`、`AI_TRANSPORT_MAX_RETRIES`、`AI_SEMANTIC_MAX_RETRIES` | 默认适合本地开发；生产可按模型稳定性和响应时长调整。 |

未配置真实模型 key 时，部分创作链路会使用本地确定性 fallback，方便开发验证，但不会产生真实 AI 质量结果。

## Stripe 支付配置

真实支付闭环必须配置以下变量：

| 变量 | 怎么配置 |
| --- | --- |
| `STRIPE_SECRET_KEY` | Stripe Dashboard 的 test/live secret key，例如 `sk_test_...` 或 `sk_live_...`。 |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook endpoint 的 signing secret，本地可用 Stripe CLI `stripe listen --forward-to localhost:8000/api/billing/stripe/webhook` 获取 `whsec_...`。 |
| `STRIPE_PRICE_VIP_MONTHLY` | Stripe Product/Price 中创建 VIP 月付 recurring monthly price 后填写 `price_...`。 |
| `STRIPE_PRICE_VIP_YEARLY` | Stripe Product/Price 中创建 VIP 年付 recurring yearly price 后填写 `price_...`。 |
| `STRIPE_PRICE_VIP_LIFETIME` | Stripe Product/Price 中创建 VIP 永久会员 one-time price 后填写 `price_...`。 |
| `BILLING_RETURN_URL` | Checkout 完成或取消后返回的前端会员页，本地默认 `http://localhost:5173/billing`。 |
| `STRIPE_SUCCESS_URL`、`STRIPE_CANCEL_URL` | 可选；为空时后端会基于 `BILLING_RETURN_URL` 生成 success/cancel URL。 |
| `STRIPE_CUSTOMER_PORTAL_RETURN_URL` | 可选；为空时 Customer Portal 返回 `BILLING_RETURN_URL`。 |
| `BILLING_ORDER_NO_PREFIX` | 内部订单号前缀，默认 `AIAC`。 |
| `BILLING_CHECKOUT_REUSE_MINUTES` | 可复用未完成 Checkout Session 的分钟数。 |
| `BILLING_SUCCESS_POLL_MAX_SECONDS` | 前端支付成功页轮询后端履约状态的建议最长秒数。 |

`STRIPE_PRICE_PRO` 和 `STRIPE_PRICE_PREMIUM` 是旧价格配置兼容项；新的 VIP 购买入口使用 `STRIPE_PRICE_VIP_MONTHLY`、`STRIPE_PRICE_VIP_YEARLY`、`STRIPE_PRICE_VIP_LIFETIME`。

## 会员和额度配置

| 变量 | 怎么配置 |
| --- | --- |
| `FREE_ARTICLE_GENERATION_LIMIT`、`FREE_STOCK_SEARCH_LIMIT` | 免费用户文章生成和图库搜索额度。 |
| `FREE_ALLOWED_IMAGE_PROVIDERS` | 免费用户可用 provider，默认 `svg,mermaid,iconify,openverse,pexels`。 |
| `VIP_ALLOWED_IMAGE_PROVIDERS` | VIP 用户可用 provider，默认包含所有已接入图片、图标、生图和表情包来源。 |
| `VIP_MAX_CONCURRENT_RUNS` | VIP 用户最大并发创作任务数。 |
| `VIP_MAX_ASSET_SLOTS_PER_ARTICLE` | VIP 单篇文章最大素材槽位数。 |
| `ADMIN_MEMBERSHIP_BYPASS_ENABLED` | 管理员是否跳过会员额度限制；默认 `false`，不跳过账号状态、CSRF 和系统安全保护。本地 demo 或运营补偿需要显式开启。 |

## 智能体日志与统计配置

| 变量 | 怎么配置 |
| --- | --- |
| `AGENT_EXECUTION_LOG_ENABLED` | 是否启用 5 个主智能体的结构化执行日志，默认 `true`。 |
| `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED` | 是否记录脱敏后的结构化 input/output payload，默认 `false`；生产需按隐私策略显式开启。 |
| `AGENT_EXECUTION_LOG_PROMPT_ENABLED` | 是否记录脱敏和截断后的 prompt，默认 `false`；生产需按隐私策略显式开启。 |
| `AGENT_EXECUTION_LOG_MAX_PROMPT_BYTES` | 单条日志 prompt 最大字节数，默认 `20480`。 |
| `AGENT_EXECUTION_LOG_MAX_JSON_BYTES` | 单条日志 JSON payload 最大字节数，默认 `65536`。 |
| `AGENT_METRICS_CACHE_TTL_SECONDS` | `/api/admin/agent-metrics` Redis 统计缓存 TTL，默认 `3600` 秒。 |

## 配图生成配置

当前配图链路支持 Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、本地表情包模板、Imgflip、GIPHY、Bing 表情包搜索、SVG 概念图，以及本地或腾讯云 COS 统一存储：

| 场景 | 变量 | 怎么配置 |
| --- | --- | --- |
| Provider 策略 | `IMAGE_PROVIDER_POLICY_CONFIG`、`IMAGE_FALLBACK_POLICY_CONFIG` | 可填 JSON/YAML 字符串或配置路径，用于控制 provider 启停、成本层级、必需配置和按 `visual_type` 的 fallback chain。 |
| 本地 mock | `ASSET_PROVIDER_MOCK_MODE` | 设为 `true` 时不调用第三方 API，生成本地可验证素材，适合浏览器验收。 |
| 素材限制 | `MAX_ASSET_BYTES`、`MAX_ASSET_SLOTS_PER_ARTICLE`、`ASSET_GENERATION_MAX_CONCURRENCY`、`ASSET_SLOT_FAILURE_POLICY`、`ASSET_QUALITY_GATE_ENABLED`、`ASSET_DERIVATIVES_ENABLED` | 控制下载大小、素材槽位、并行配图并发上限、单槽失败策略、质量门和衍生图开关。 |
| 图库 | `PEXELS_API_KEY`、`UNSPLASH_ACCESS_KEY`、`PIXABAY_API_KEY`、`OPENVERSE_CLIENT_ID`、`OPENVERSE_CLIENT_SECRET` | 需要真实图库素材时按 provider 申请并填写；Openverse 认证是可选项。 |
| 图库基础 URL | `PEXELS_API_BASE_URL`、`UNSPLASH_API_BASE_URL`、`PIXABAY_API_BASE_URL`、`OPENVERSE_API_BASE_URL` | 默认使用官方 API，一般不需要改。 |
| 图库安全和授权 | `UNSPLASH_CONTENT_FILTER`、`UNSPLASH_DOWNLOAD_TRACKING_ENABLED`、`PIXABAY_SAFESEARCH`、`OPENVERSE_ALLOWED_LICENSES` | 保持默认即可；生产如有版权策略可收紧。 |
| Gemini / Nano Banana | `GEMINI_API_KEY`、`GEMINI_IMAGE_MODEL` | 需要 AI 生图 provider `nano_banana` 时填写。 |
| OpenAI Images | `OPENAI_API_KEY`、`OPENAI_IMAGE_MODEL`、`OPENAI_IMAGE_QUALITY`、`OPENAI_IMAGE_OUTPUT_FORMAT`、`OPENAI_IMAGE_MODERATION` | 需要 OpenAI 图片生成时填写；`OPENAI_IMAGE_MODEL` 留空则按服务默认策略处理。 |
| 图标和 Mermaid | `ICONIFY_API_BASE_URL`、`MERMAID_CLI_PATH`、`MERMAID_RENDER_TIMEOUT_SECONDS`、`MERMAID_DEFAULT_OUTPUT_FORMAT`、`MERMAID_PUBLISH_OUTPUT_FORMAT` | Mermaid 真实渲染需要本机或容器内安装 `mmdc`。 |
| Bing 表情包搜索 | `BING_IMAGE_SEARCH_ENDPOINT`、`BING_SEARCH_API_KEY` | 需要 Bing 图片搜索时填写 Azure/Bing Search key。 |
| 表情包 | `GIPHY_API_KEY`、`GIPHY_API_BASE_URL`、`IMGFLIP_API_BASE_URL`、`IMGFLIP_USERNAME`、`IMGFLIP_PASSWORD`、`LOCAL_MEME_TEMPLATE_DIR` | 需要 GIPHY 或 Imgflip 时填写对应账号；本地模板目录默认 `backend/assets/meme-templates`。 |

- `ASSET_PROVIDER_MOCK_MODE=true` 时，所有 provider 会生成本地可验证 SVG，不调用外部 API，适合本地浏览器验收。
- `ASSET_GENERATION_MAX_CONCURRENCY=1` 时配图槽按串行方式执行；默认 `3` 会在不同配图槽之间并发执行 provider I/O 和素材存储，最终 `Asset` 落库仍按 slot 顺序归并。
- `ASSET_STORAGE_BACKEND=local` 时素材写入 `GENERATED_ASSETS_DIR` 并通过 `/generated-assets` 访问。
- `ASSET_STORAGE_BACKEND=tencent_cos` 时需要配置 `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET` 和 `COS_PUBLIC_BASE_URL`，最终素材会统一上传腾讯云 COS。
- 系统只上传最终选中的素材，不会把所有搜索候选都持久化。
- 真实模式下 `nano_banana` 和 `openai_image` 会检查 `ai_image_generation` 权益和剩余额度，`mermaid` 会检查 `MERMAID_CLI_PATH` 是否可执行，不满足时自动进入 fallback。
- 外部图库和表情包下载会校验响应 MIME，避免把非图片内容写入素材；Iconify 会生成语义图标卡片，不直接把裸图标插入正文。
- `IMAGE_FALLBACK_POLICY_CONFIG` 可按 `visual_type` 自定义降级链；`IMAGE_PROVIDER_POLICY_CONFIG` 可控制 provider 启用、必需配置和成本层级。

## 存储配置

| 场景 | 变量 | 怎么配置 |
| --- | --- | --- |
| 本地素材存储 | `ASSET_STORAGE_BACKEND=local`、`GENERATED_ASSETS_DIR`、`GENERATED_ASSETS_URL_PATH`、`ASSET_DOWNLOAD_TIMEOUT_SECONDS` | 本地开发默认即可，后端会通过 `/generated-assets` 暴露生成素材。 |
| 腾讯云 COS | `ASSET_STORAGE_BACKEND=tencent_cos`、`COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET`、`COS_PUBLIC_BASE_URL`、`COS_ASSET_PREFIX` | 生产建议使用 COS；`COS_PUBLIC_BASE_URL` 填 CDN 或 bucket 公网访问域名。 |
| S3 兼容预留 | `S3_ENDPOINT`、`S3_ACCESS_KEY_ID`、`S3_SECRET_ACCESS_KEY`、`S3_BUCKET`、`S3_PUBLIC_BASE_URL` | 当前作为 S3 兼容对象存储预留配置，启用前需确认对应 storage 实现。 |

## 会话、安全和观测配置

| 场景 | 变量 | 怎么配置 |
| --- | --- | --- |
| Cookie | `SESSION_COOKIE_NAME`、`CSRF_COOKIE_NAME`、`COOKIE_SECURE` | 本地 HTTP 用 `COOKIE_SECURE=false`；生产 HTTPS 必须设为 `true`。 |
| Session 生命周期 | `SESSION_IDLE_MINUTES`、`SESSION_ABSOLUTE_HOURS`、`ADMIN_SESSION_ABSOLUTE_HOURS` | 控制普通用户和管理员 session 有效期，生产可按安全要求收紧。 |
| LangSmith | `ENABLE_LANGSMITH`、`LANGSMITH_API_KEY` | 需要链路追踪时设 `ENABLE_LANGSMITH=true` 并填写 key。 |

## 数据库迁移

```bash
.venv/bin/alembic upgrade head
```

Alembic 会从 `DATABASE_URL` 读取数据库连接。执行生产迁移前请先确认目标库、账号权限和备份策略。
