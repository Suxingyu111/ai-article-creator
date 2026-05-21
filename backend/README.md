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

## 配图生成配置

当前配图链路支持 Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、本地表情包模板、Imgflip、GIPHY、Bing 表情包搜索、SVG 概念图，以及本地或腾讯云 COS 统一存储：

```bash
IMAGE_PROVIDER_POLICY_CONFIG=
IMAGE_FALLBACK_POLICY_CONFIG=
PEXELS_API_KEY=你的_Pexels_API_Key
UNSPLASH_ACCESS_KEY=你的_Unsplash_Access_Key
PIXABAY_API_KEY=你的_Pixabay_API_Key
OPENVERSE_API_BASE_URL=https://api.openverse.org
GEMINI_API_KEY=你的_Gemini_API_Key
GEMINI_IMAGE_MODEL=gemini-2.5-flash-image
OPENAI_API_KEY=你的_OpenAI_API_Key
OPENAI_IMAGE_MODEL=gpt-image-1
BING_SEARCH_API_KEY=你的_Bing_Search_API_Key
GIPHY_API_KEY=你的_GIPHY_API_Key
IMGFLIP_USERNAME=你的_Imgflip_用户名
IMGFLIP_PASSWORD=你的_Imgflip_密码
MERMAID_CLI_PATH=mmdc
MERMAID_DEFAULT_OUTPUT_FORMAT=svg
MERMAID_PUBLISH_OUTPUT_FORMAT=png
ICONIFY_API_BASE_URL=https://api.iconify.design
ASSET_STORAGE_BACKEND=local
GENERATED_ASSETS_DIR=generated-assets
GENERATED_ASSETS_URL_PATH=/generated-assets
ASSET_DOWNLOAD_TIMEOUT_SECONDS=30
ASSET_QUALITY_GATE_ENABLED=true
```

- `ASSET_PROVIDER_MOCK_MODE=true` 时，所有 provider 会生成本地可验证 SVG，不调用外部 API，适合本地浏览器验收。
- `ASSET_STORAGE_BACKEND=local` 时素材写入 `GENERATED_ASSETS_DIR` 并通过 `/generated-assets` 访问。
- `ASSET_STORAGE_BACKEND=tencent_cos` 时需要配置 `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET` 和 `COS_PUBLIC_BASE_URL`，最终素材会统一上传腾讯云 COS。
- 系统只上传最终选中的素材，不会把所有搜索候选都持久化。
- 真实模式下 `nano_banana` 和 `openai_image` 会检查 `ai_image_generation` 权益和剩余额度，`mermaid` 会检查 `MERMAID_CLI_PATH` 是否可执行，不满足时自动进入 fallback。
- 外部图库和表情包下载会校验响应 MIME，避免把非图片内容写入素材；Iconify 会生成语义图标卡片，不直接把裸图标插入正文。
- `IMAGE_FALLBACK_POLICY_CONFIG` 可按 `visual_type` 自定义降级链；`IMAGE_PROVIDER_POLICY_CONFIG` 可控制 provider 启用、必需配置和成本层级。

## 数据库迁移

```bash
.venv/bin/alembic upgrade head
```

Alembic 会从 `DATABASE_URL` 读取数据库连接。执行生产迁移前请先确认目标库、账号权限和备份策略。
