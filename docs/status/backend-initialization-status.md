# 后端项目初始化状态

更新时间：2026-05-19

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
- 已补充用户模块实现，详见 `docs/status/user-module-implementation-status.md`。

## 当前业务约束

- 已接入真实注册登录和 session cookie，创作任务接口不再使用固定开发用户 `user_dev`。
- 当前任务创建已接入会员权益检查、文章生成配额扣减和 `quota_transactions` 流水。
- 当前 SSE 已在 AI 核心创作流程批次新增 `follow=true` 实时订阅模式，仍基于 MySQL 轮询读取新事件；Redis Stream 阻塞订阅仍未接入。
- `resume-title` 和 `resume-outline` 已校验任务状态，但还没有真实 LangGraph resume 调用。
- arq worker 已在 AI 核心创作流程批次注册 `generate_article_run` 任务函数；当前实现使用自研串行 runner，保留后续 LangGraph 化空间。
- Stripe、Pexels、GIPHY、Gemini、S3 等外部 provider 只完成配置入口和数据模型预留，尚未接入真实调用；用户模块当前完成内部订阅快照、权益和配额初始化。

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
  - 结果：通过，10 个测试全部通过。
  - 覆盖：健康检查、注册登录、session、CSRF、用户隔离、管理员禁用、配额调整、创作任务创建、任务详情、SSE 初始事件、取消幂等、标题恢复状态校验。
- `backend/.venv/bin/ruff check .`
  - 结果：通过。
  - 覆盖：后端应用、模型、迁移脚本和测试代码的基础静态检查。
- `DATABASE_URL=sqlite+aiosqlite:////tmp/ai_article_creator_migration_check.sqlite backend/.venv/bin/alembic upgrade head`
  - 结果：通过，并已清理临时 SQLite 文件。
  - 覆盖：Alembic 异步迁移入口、首个 schema 迁移和用户模块迁移可执行性。

## 下一步建议

- 接入真实 Stripe Checkout、Customer Portal、webhook 和 Entitlements 同步。
- 接入邮件服务，完成邮箱验证和密码重置 token 的真实投递与消费。
- 接入 Redis Stream，将 `article_run_events` 与实时 SSE 推送打通。
- 将当前自研串行创作 runner 演进为 LangGraph 工作流，补充更细粒度的可恢复 checkpoint。
- 补充 Stripe webhook 幂等处理、Entitlements 同步和后台管理查询接口。
