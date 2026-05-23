# 用户模块实现状态

更新时间：2026-05-19

## 已完成范围

- 根据 `docs/design/user-module-design.md` 的 Review 方案，实现首版用户模块的前后端闭环。
- 后端替换固定开发用户占位，`app.api.deps.get_current_user()` 现在从 session cookie 解析真实用户。
- 后端新增认证能力：
  - 注册。
  - 登录。
  - 退出。
  - session 查询。
  - 当前用户资料查询与更新。
  - 修改密码。
  - 登录设备列表与撤销。
  - 密码重置接口占位响应。
- 后端新增管理员能力：
  - 用户列表。
  - 用户详情。
  - 禁用用户。
  - 恢复用户。
  - 管理员配额调整。
  - 管理员审计日志列表。
- 后端新增或增强数据模型：
  - `users` 增补邮箱验证、头像、语言、时区、登录时间、密码变更时间、锁定和软删除字段。
  - `auth_sessions`
  - `email_verification_tokens`
  - `password_reset_tokens`
  - `user_security_events`
  - `admin_audit_logs`
  - `quota_balances` 增加 `(user_id, quota_type, period)` 唯一约束。
  - `user_entitlements` 增加 `(user_id, lookup_key)` 唯一约束。
- 后端注册成功后初始化 Free 订阅、默认权益和当月配额。
- 后端创作任务创建前已接入：
  - 登录态校验。
  - CSRF 校验。
  - 用户状态校验。
  - 配图策略权益校验。
  - `article_generation` 配额扣减。
  - `quota_transactions` 流水记录。
- 前端新增认证 API、管理员 API、认证类型和 `authStore`。
- 前端登录页从开发占位替换为真实登录/注册表单。
- 2026-05-23 登录和注册成功后的前端落点统一为首页 `/`，即使登录页带有 `redirect` query 也不再跳转到文章库或工作台。
- 前端路由新增登录态守卫和管理员守卫。
- 前端应用壳根据用户角色展示或隐藏管理后台入口，并提供退出登录。
- 前端账户设置页接入资料更新、修改密码和登录设备展示。
- 前端会员额度面板从当前用户真实配额读取。
- 前端管理后台接入真实用户列表、禁用/恢复用户和配额补偿操作。
- 新增接口文档 `docs/api/user-module-api.md`。

## 涉及模块

### 后端

- 认证依赖：`backend/app/api/deps.py`
- API 路由：
  - `backend/app/api/routes/auth.py`
  - `backend/app/api/routes/admin.py`
  - `backend/app/api/routes/article_runs.py`
- 服务模块：
  - `backend/app/services/auth.py`
  - `backend/app/services/admin_users.py`
  - `backend/app/services/article_runs.py`
- 数据模型：
  - `backend/app/models/users.py`
  - `backend/app/models/auth.py`
  - `backend/app/models/billing.py`
- 数据迁移：
  - `backend/migrations/versions/20260519_0002_user_module_schema.py`
- 测试：
  - `backend/tests/test_auth_users.py`
  - `backend/tests/test_article_runs.py`

### 前端

- API：
  - `frontend/src/api/http.ts`
  - `frontend/src/api/auth.ts`
  - `frontend/src/api/admin.ts`
- Store：`frontend/src/stores/auth.ts`
- 类型：`frontend/src/types/auth.ts`
- 路由：`frontend/src/router/index.ts`
- 页面：
  - `frontend/src/views/AuthView.vue`
  - `frontend/src/views/SettingsView.vue`
  - `frontend/src/views/AdminView.vue`
  - `frontend/src/views/BillingView.vue`
- 布局与组件：
  - `frontend/src/layouts/AppShell.vue`
  - `frontend/src/components/QuotaPanel.vue`

## 权限和业务约束

- 浏览器主登录态使用服务端 session cookie，cookie 名默认为 `aiac_session`。
- 写请求必须携带 `X-CSRF-Token`，前端从登录响应或 `aiac_csrf` cookie 同步。
- 普通用户只能访问自己的文章任务和事件流。
- 管理员接口统一走 `/api/admin/*`，普通用户访问返回 `403 forbidden`。
- 管理员禁用用户时会撤销该用户所有 active sessions。
- 系统拒绝管理员禁用自己，且拒绝禁用最后一个 active admin。
- 本地开发默认 `admin@example.com` 注册为管理员；生产环境应通过 `BOOTSTRAP_ADMIN_EMAIL` 配置控制。
- 当前 Stripe Checkout、Customer Portal 和真实 webhook 同步尚未接入，本次实现的是内部订阅快照、权益和配额初始化闭环。
- 密码重置接口当前返回安全占位响应，尚未接入邮件发送和 token 完整消费流程。
- 管理员后台默认不展示用户文章正文全文，符合设计中的用户内容隐私边界。

## 已执行验证

- `backend/.venv/bin/python -m pytest`
  - 结果：通过，10 个测试全部通过。
  - 覆盖：注册登录、session、CSRF、用户隔离、管理员禁用、配额调整、创作任务创建/详情/SSE/取消/HITL 状态校验、健康检查。
- `backend/.venv/bin/ruff check .`
  - 结果：通过。
  - 覆盖：后端应用、模型、服务、迁移和测试代码静态检查。
- `DATABASE_URL=sqlite+aiosqlite:////tmp/ai_article_creator_user_module_migration.sqlite backend/.venv/bin/alembic upgrade head`
  - 结果：通过，并已清理临时 SQLite 文件。
  - 覆盖：初始迁移和用户模块迁移可执行性。
- `frontend/npm run test:unit`
  - 结果：通过，3 个测试文件、6 个测试用例全部通过。
  - 覆盖：认证 API 客户端、CSRF 请求头、创作任务 API 客户端、结构化错误、路由权限元信息。
- `frontend/npm run build`
  - 结果：通过。
  - 覆盖：`vue-tsc` 类型检查和 Vite 生产构建。
- 浏览器端到端验证
  - 结果：通过。
  - 覆盖：真实浏览器打开登录页、普通用户登录/注册、创建文章创作任务、工作台读取真实 run、SSE 显示 `run.created`、账户资料保存、管理员注册、管理员后台用户列表、禁用普通用户、配额补偿、控制台 error 检查。
  - 截图：`output/playwright/user-module-admin.png`。

## 下一步建议

- 接入真实 Stripe Checkout、Customer Portal、webhook 和 Entitlements 同步。
- 接入邮件服务，完成邮箱验证和密码重置 token 的真实投递与消费。
- 进一步拆分管理员角色，例如运营、客服、财务、技术管理员。
- 后端完成 Redis Stream SSE 后，前端继续增强断线续传和任务完成后连接关闭。
- 建立后台审计日志详情页和安全事件页面。
