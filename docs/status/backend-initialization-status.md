# 后端项目初始化状态

更新时间：2026-05-18

## 已完成范围

- 初始化 `backend/` Python 项目，使用 FastAPI、Pydantic v2、SQLAlchemy 2.x、Alembic、Redis/arq 依赖组合。
- 建立 API 应用入口 `app.main:create_app`，统一挂载 `/api` 路由和业务错误处理。
- 建立异步数据库连接入口 `app.core.db`，默认从 `DATABASE_URL` 读取连接，测试可通过依赖覆盖注入 SQLite。
- 根据总体设计方案建立核心 ORM 模型：
  - `users`
  - `articles`
  - `article_versions`
  - `article_runs`
  - `article_run_events`
  - `assets`
  - `subscriptions`
  - `user_entitlements`
  - `quota_balances`
  - `quota_transactions`
  - `agent_execution_logs`
  - `stripe_events`
- 建立 Alembic 配置和首个迁移 `20260518_0001_initial_backend_schema.py`。
- 实现创作任务初始化 API：
  - `POST /api/articles/runs`
  - `GET /api/articles/runs/{run_id}`
  - `POST /api/articles/runs/{run_id}/cancel`
  - `POST /api/articles/runs/{run_id}/resume-title`
  - `POST /api/articles/runs/{run_id}/resume-outline`
  - `GET /api/articles/runs/{run_id}/events`
- 实现 `run.created` 和 `run.cancelled` 事件写入，SSE 当前支持历史事件回放。
- 增加 `backend/.env.example`、`backend/README.md` 和根目录 `.gitignore`。
- 增加后端接口文档 `docs/api/backend-initial-api.md`。

## 当前业务约束

- 当前没有真实登录注册，接口通过固定开发用户 `user_dev` 占位。后续接入账号体系时，需要替换 `app.api.deps.get_current_user()`。
- 当前任务创建尚未接入会员配额扣减，只保存任务和事件。后续应在创建任务前增加会员计划、文章额度和配图权限检查。
- 当前 SSE 先基于 MySQL 表回放事件，没有接入 Redis Stream 的实时阻塞订阅和断线续传。
- `resume-title` 和 `resume-outline` 已校验任务状态，但还没有真实 LangGraph resume 调用。
- arq worker 只保留配置入口，尚未注册 LangGraph 工作流任务函数。
- Stripe、Pexels、GIPHY、Gemini、S3 等外部 provider 只完成配置入口和数据模型预留，尚未接入真实调用。

## 涉及模块

- 后端应用入口：`backend/app/main.py`
- API 路由：`backend/app/api/router.py`、`backend/app/api/routes/`
- 配置与数据库：`backend/app/core/config.py`、`backend/app/core/db.py`
- 数据模型：`backend/app/models/`
- 请求响应模型：`backend/app/schemas/`
- 创作任务服务：`backend/app/services/article_runs.py`
- Worker 入口：`backend/app/workers/arq_worker.py`
- 测试：`backend/tests/`

## 已执行验证

- `backend/.venv/bin/python -m pytest`
  - 结果：通过，4 个测试全部通过。
  - 覆盖：健康检查、创作任务创建、任务详情、SSE 初始事件、取消幂等、标题恢复状态校验。
- `backend/.venv/bin/ruff check .`
  - 结果：通过。
  - 覆盖：后端应用、模型、迁移脚本和测试代码的基础静态检查。
- `DATABASE_URL=sqlite+aiosqlite:////tmp/ai_article_creator_migration_check.sqlite backend/.venv/bin/alembic upgrade head`
  - 结果：通过，并已清理临时 SQLite 文件。
  - 覆盖：Alembic 异步迁移入口和首个 schema 迁移可执行性。

## 下一步建议

- 接入真实注册登录和密码/JWT/Session 方案，替换开发用户占位。
- 实现会员计划和配额服务，补齐任务创建前的额度检查与 `quota_transactions` 记录。
- 接入 Redis Stream，将 `article_run_events` 与实时 SSE 推送打通。
- 建立 LangGraph 工作流骨架，把标题和大纲 HITL 状态推进到 `waiting_title`、`waiting_outline`。
- 补充 Stripe webhook 幂等处理、Entitlements 同步和后台管理查询接口。
