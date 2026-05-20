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

当前配图最小真实闭环支持 Pexels 搜索下载和本地 SVG fallback：

```bash
PEXELS_API_KEY=你的_Pexels_API_Key
GENERATED_ASSETS_DIR=generated-assets
GENERATED_ASSETS_URL_PATH=/generated-assets
ASSET_DOWNLOAD_TIMEOUT_SECONDS=30
```

- 配置 `PEXELS_API_KEY` 后，`pexels` 配图槽会调用 Pexels Search API，下载首张候选图到 `GENERATED_ASSETS_DIR`，并写入 `Asset.storage_url`。
- 不配置 `PEXELS_API_KEY`、Pexels 无结果或下载失败时，会生成安全 SVG 概念图文件，保证文章仍有可访问配图。
- `GENERATED_ASSETS_DIR` 是 API 进程本地目录；生产环境如果有多实例部署，应继续接入 S3/COS 等对象存储，避免实例切换后素材丢失。

## 数据库迁移

```bash
.venv/bin/alembic upgrade head
```

Alembic 会从 `DATABASE_URL` 读取数据库连接。执行生产迁移前请先确认目标库、账号权限和备份策略。
