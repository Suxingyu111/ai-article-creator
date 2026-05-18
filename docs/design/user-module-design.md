# 用户模块设计方案

## 版本记录

| 版本 | 日期 | 状态 | 负责人 | 说明 |
| --- | --- | --- | --- | --- |
| v0.1 | 2026-05-19 | Review | Codex | 基于平台总体设计、当前后端初始化状态、FastAPI/OWASP/Stripe 公开文档，形成用户模块正式设计方案。 |

## 1. 设计状态

当前状态：`Review`

本文档用于评审 AI 图文创作平台首版用户模块设计。评审通过后，可将状态调整为 `Approved`，再进入完整执行模式。

本文档只描述设计方案，不代表已经完成代码实现、接口文档更新或数据库迁移。

## 2. 设计依据

### 2.1 项目内依据

- 平台总体设计要求 MVP 支持注册登录、个人文章库、免费/VIP 权益，以及管理后台查看用户、订阅、配额、任务状态、智能体耗时、成功率和失败原因。
- 当前后端已经预留 `users`、`subscriptions`、`user_entitlements`、`quota_balances`、`quota_transactions` 等核心模型。
- 当前鉴权仍处于初始化占位态，`app.api.deps.get_current_user()` 固定注入 `user_dev`，后续需要替换为真实登录态。
- 当前文章创作任务服务已经按照 `ArticleRun.user_id == current_user.id` 做资源归属查询，是用户数据隔离的初始基础。

### 2.2 外部依据

- Context7 查询 FastAPI 文档后确认：FastAPI 推荐通过 dependency 链集中处理当前用户解析、账号状态检查、权限失败响应和接口保护。
- FastAPI 官方 OAuth2/JWT 示例展示了 `get_current_user`、`get_current_active_user`、JWT `sub` 解析、`401` 鉴权失败和 dependency 复用模式。
- OWASP Authorization Cheat Sheet 建议默认拒绝、最小权限、集中权限检查，并区分角色权限和资源级访问控制。
- OWASP Session Management Cheat Sheet 建议会话 ID 只作为客户端标识，敏感会话状态存储在服务端，并使用 `Secure`、`HttpOnly`、`SameSite` 等 cookie 属性。
- OWASP CSRF Prevention Cheat Sheet 建议在 cookie 会话场景下配合 CSRF 防护，避免跨站请求滥用。
- Stripe 订阅、Customer Portal、Entitlements 文档说明了订阅状态、账单门户、webhook 和 active entitlements 需要与平台内部用户权益同步。

## 3. 目标与非目标

### 3.1 目标

- 替换开发态固定用户，建立真实注册、登录、退出、会话和当前用户机制。
- 支持普通用户管理个人资料、安全设置、订阅权益和配额使用。
- 支持管理员查看和管理用户、订阅、配额、任务、智能体指标和审计记录。
- 保证普通用户只能访问自己的文章、任务、素材、订阅和配额。
- 保证管理员能力独立走 `/api/admin/*`，所有敏感管理操作可审计、可追踪、可回滚分析。
- 将用户模块与会员配额、Stripe 订阅、创作任务创建、SSE 事件流和后台统计打通。

### 3.2 非目标

首版不包含以下能力：

- 企业组织、团队空间、团队角色和多人协作。
- OAuth 社交登录，例如 Google、GitHub、微信、飞书。
- 复杂客服代操作或用户身份切换。
- 多租户企业隔离和组织级账单。
- 原生移动端登录态管理。
- 完整 IAM 权限系统和可配置权限矩阵。

这些能力应在个人创作者版稳定后单独设计。

## 4. 用户类型与权限边界

### 4.1 用户类型

| 类型 | `role` | 说明 |
| --- | --- | --- |
| 普通用户 | `user` | 平台主要使用者，可以创作文章、管理个人内容、订阅会员和查看个人用量。 |
| 管理员 | `admin` | 平台运营和技术管理者，可以访问管理后台，查看跨用户运营数据并执行受控管理操作。 |

首版保留当前 `UserRole.user` 和 `UserRole.admin` 两级角色。后续如需区分运营、客服、财务、技术管理员，应扩展为角色表和权限表，而不是继续向 `role` 字段硬编码更多业务权限。

### 4.2 普通用户能力

普通用户可以：

- 注册、登录、退出。
- 查看和编辑个人资料。
- 修改密码、查看登录设备、撤销其他会话。
- 查看个人订阅、权益、配额余额和配额流水。
- 创建文章创作任务。
- 查看自己的文章库、文章详情、文章版本、素材和任务事件流。
- 在标题和大纲阶段提交 Human-in-the-loop 确认结果。
- 在编辑器中执行局部重写、替换配图、导出内容。
- 进入 Stripe Checkout 购买订阅。
- 进入 Stripe Customer Portal 管理账单、支付方式和取消订阅。
- 归档或软删除自己的文章。
- 申请账号注销。

普通用户不可以：

- 访问其他用户的文章、任务、素材、订阅或配额。
- 直接修改自己的会员计划、权益或配额余额。
- 访问 `/api/admin/*`。
- 查看全站任务、成本、失败原因和用户列表。

### 4.3 管理员能力

管理员可以：

- 查看用户列表、用户详情、账号状态和最近登录信息。
- 查看用户订阅、权益、配额余额、配额流水。
- 查看全站创作任务、失败任务、智能体日志、成本指标和 provider 错误分布。
- 禁用或启用用户账号。
- 调整用户内部权益或运营补偿配额。
- 查看审计日志和安全事件。
- 对失败任务标记处理状态或添加内部备注。

管理员不应该：

- 通过普通用户接口绕过配额创建任务。
- 无审计查看或导出用户正文全文。
- 删除审计日志。
- 禁用最后一个有效管理员账号。
- 修改自己的角色或禁用自己的账号。
- 直接修改 Stripe 真实订阅状态；订阅状态应以 Stripe webhook 为准。

### 4.4 权限模型原则

用户模块采用“轻量 RBAC + 资源归属检查 + 属性约束”的组合：

- RBAC：用 `role` 判断普通用户和管理员入口。
- 资源归属检查：普通业务接口必须按 `resource.user_id == current_user.id` 过滤。
- 属性约束：账号状态、订阅状态、会员计划、配额余额、功能权益共同决定具体能力。
- 默认拒绝：未显式允许的操作全部拒绝。
- 最小权限：管理员接口按后台场景拆分，避免一个 admin guard 覆盖所有敏感操作。
- 服务端权威：前端路由守卫只做体验优化，权限判定必须以后端为准。

## 5. 账号状态设计

### 5.1 用户状态

沿用当前 `UserStatus`，并补充语义：

| 状态 | 说明 | 登录 | 创作 | 管理后台可见 |
| --- | --- | --- | --- | --- |
| `active` | 正常账号 | 允许 | 允许 | 是 |
| `disabled` | 管理员禁用或风控冻结 | 拒绝 | 拒绝 | 是 |
| `deleted` | 用户注销或软删除 | 拒绝 | 拒绝 | 默认隐藏，可筛选查看 |

### 5.2 账号状态变化规则

- 注册后默认 `active`。
- 用户主动注销后进入 `deleted`，个人内容按合规策略保留、匿名化或延迟清理。
- 管理员禁用账号时必须填写 `reason`，写入 `admin_audit_logs`。
- 禁用账号时应撤销该用户所有 active sessions。
- 账号从 `disabled` 恢复为 `active` 时不自动恢复已过期订阅或已消耗配额。
- `deleted` 账号默认不可恢复；如业务需要恢复，必须单独设计恢复流程。

## 6. 认证与会话设计

### 6.1 认证方式选择

首版推荐使用服务端会话 cookie，而不是把 JWT 存入 `localStorage`。

原因：

- 当前产品是 Vue SPA + FastAPI API 的同源或同站点 Web 应用，cookie 会话更贴近浏览器安全模型。
- `HttpOnly` cookie 可以降低 XSS 直接窃取 token 的风险。
- SSE 事件流、管理后台和普通 API 都可以自然复用同一登录态。
- 服务端 session 方便实现管理员禁用、密码修改后撤销会话、设备管理和强制登出。

FastAPI 侧仍采用官方文档推荐的 dependency 链设计：

- `get_current_user()`：从 session cookie 解析当前用户。
- `require_active_user()`：检查用户存在且状态为 `active`。
- `require_admin()`：检查用户为 active 管理员。
- `require_admin_step_up()`：检查管理员已完成短时敏感操作验证。

后续如需开放第三方 API 或 CLI，可额外设计 Bearer token，不应与浏览器主会话混用。

### 6.2 Cookie 策略

建议设置：

| Cookie | 用途 | 属性 |
| --- | --- | --- |
| `__Host-aiac_session` | 登录会话 ID | `HttpOnly`、`Secure`、`SameSite=Lax`、`Path=/`、不设置 `Domain` |
| `aiac_csrf` | CSRF 双提交或绑定 token | `Secure`、`SameSite=Lax`、`Path=/`，是否 `HttpOnly` 取决于 CSRF 实现 |

生产环境必须启用 HTTPS。开发环境可以通过配置允许非 `Secure` cookie，但不应影响生产默认值。

### 6.3 CSRF 策略

所有会改变服务端状态的请求必须校验 CSRF：

- `POST`
- `PUT`
- `PATCH`
- `DELETE`

前端在请求头携带：

```http
X-CSRF-Token: <token>
```

后端校验 token 与当前 session 绑定。鉴权失败返回 `401`，CSRF 校验失败返回 `403 csrf_failed`。

### 6.4 Session 生命周期

建议：

| 类型 | 普通用户 | 管理员 |
| --- | --- | --- |
| idle timeout | 2 小时 | 30 分钟 |
| absolute timeout | 14 天 | 8 小时 |
| step-up timeout | 不适用 | 30 分钟 |

触发以下事件时必须重新生成或撤销 session：

- 登录成功。
- 修改密码。
- 重置密码成功。
- 用户角色变化。
- 管理员完成 step-up 验证。
- 管理员禁用账号。
- 用户主动退出。

### 6.5 密码策略

首版建议：

- 密码长度至少 8 位，最长 128 位。
- 密码哈希使用 `argon2id` 或 `bcrypt`，不要明文存储。
- 登录失败不提示邮箱是否存在，统一返回账号或密码错误。
- 登录失败累计达到阈值后短时锁定，例如 10 分钟。
- 密码重置 token 只保存 hash，并设置短有效期，例如 30 分钟。
- 修改密码或重置密码后撤销其他 session。

## 7. 数据模型设计

### 7.1 现有 `users` 表增强

当前字段：

- `id`
- `email`
- `password_hash`
- `display_name`
- `role`
- `status`
- `created_at`
- `updated_at`

建议新增字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `email_verified_at` | datetime/null | 邮箱验证时间。 |
| `avatar_url` | string/null | 用户头像。 |
| `locale` | string | 用户语言，默认 `zh-CN`。 |
| `timezone` | string | 用户时区，默认 `Asia/Shanghai`。 |
| `last_login_at` | datetime/null | 最近登录时间。 |
| `password_changed_at` | datetime/null | 最近密码变更时间。 |
| `failed_login_count` | int | 连续失败登录次数。 |
| `locked_until` | datetime/null | 临时锁定截止时间。 |
| `deleted_at` | datetime/null | 软删除时间。 |

索引与约束：

- `email` 保持唯一索引。
- `role`、`status` 可以建立普通索引，便于后台筛选。
- `deleted_at` 可建立普通索引，便于后台筛选注销账号。

### 7.2 新增 `auth_sessions`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | session ID。 |
| `user_id` | FK users.id | 所属用户。 |
| `session_token_hash` | string | session token hash，数据库不保存明文 token。 |
| `ip_hash` | string/null | 登录 IP hash，用于安全审计。 |
| `user_agent_hash` | string/null | User-Agent hash。 |
| `created_at` | datetime | 创建时间。 |
| `last_seen_at` | datetime | 最近访问时间。 |
| `idle_expires_at` | datetime | 空闲过期时间。 |
| `absolute_expires_at` | datetime | 绝对过期时间。 |
| `revoked_at` | datetime/null | 撤销时间。 |
| `revoked_reason` | string/null | 撤销原因。 |
| `admin_verified_at` | datetime/null | 管理员敏感操作二次验证时间。 |

索引：

- `session_token_hash` 唯一索引。
- `user_id` 普通索引。
- `revoked_at`、`absolute_expires_at` 普通索引，用于清理过期 session。

### 7.3 新增 `email_verification_tokens`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | token 记录 ID。 |
| `user_id` | FK users.id | 所属用户。 |
| `token_hash` | string | token hash。 |
| `expires_at` | datetime | 过期时间。 |
| `used_at` | datetime/null | 使用时间。 |
| `created_at` | datetime | 创建时间。 |

首版可以先预留邮箱验证能力。如果产品不强制邮箱验证，也应保留字段和服务接口，便于后续打开。

### 7.4 新增 `password_reset_tokens`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | token 记录 ID。 |
| `user_id` | FK users.id | 所属用户。 |
| `token_hash` | string | token hash。 |
| `expires_at` | datetime | 过期时间。 |
| `used_at` | datetime/null | 使用时间。 |
| `created_at` | datetime | 创建时间。 |

同一个用户在短时间内重复申请重置密码时，旧 token 应失效。

### 7.5 新增 `user_security_events`

用于记录用户安全相关事件。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 事件 ID。 |
| `user_id` | FK users.id/null | 用户 ID，未知邮箱登录失败可为空。 |
| `event_type` | string | `login_succeeded`、`login_failed`、`logout`、`password_changed`、`password_reset_requested` 等。 |
| `ip_hash` | string/null | IP hash。 |
| `user_agent_hash` | string/null | User-Agent hash。 |
| `metadata_json` | JSON | 脱敏后的上下文。 |
| `created_at` | datetime | 创建时间。 |

安全事件主要用于账号安全页、风控、后台排障，不应保存密码、token 明文、完整 IP 或敏感用户输入。

### 7.6 新增 `admin_audit_logs`

用于记录管理员操作。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 审计 ID。 |
| `actor_user_id` | FK users.id | 操作管理员。 |
| `action` | string | 操作类型。 |
| `target_type` | string | 目标类型，例如 `user`、`subscription`、`quota_balance`、`article_run`。 |
| `target_id` | string | 目标 ID。 |
| `reason` | string | 管理员填写的原因。 |
| `before_json` | JSON/null | 变更前快照，需脱敏。 |
| `after_json` | JSON/null | 变更后快照，需脱敏。 |
| `ip_hash` | string/null | IP hash。 |
| `created_at` | datetime | 创建时间。 |

审计日志默认只追加，不提供普通删除接口。

### 7.7 配额表约束补强

建议为 `quota_balances` 增加唯一约束：

```text
unique(user_id, quota_type, period)
```

原因是用户模块注册、订阅续费、管理员补偿、webhook 重放都可能触发配额初始化或刷新。唯一约束可以防止同一周期同一配额出现多条余额。

`quota_transactions` 已有 `idempotency_key` 唯一约束，应继续用于扣减、返还、补偿和 webhook 刷新幂等。

## 8. 后端模块设计

### 8.1 目录建议

```text
backend/app/api/routes/auth.py
backend/app/api/routes/me.py
backend/app/api/routes/admin/users.py
backend/app/api/routes/admin/audit.py
backend/app/api/routes/admin/quotas.py
backend/app/services/auth.py
backend/app/services/users.py
backend/app/services/admin_users.py
backend/app/services/authorization.py
backend/app/services/audit.py
backend/app/core/security.py
backend/app/schemas/auth.py
backend/app/schemas/users.py
backend/app/schemas/admin.py
```

### 8.2 核心 dependency

| dependency | 职责 |
| --- | --- |
| `get_current_user` | 从 session cookie 解析当前用户；无登录态返回 `401 unauthenticated`。 |
| `require_active_user` | 检查当前用户 `status == active`；禁用或删除返回 `403 account_disabled`。 |
| `require_admin` | 检查当前用户为 active admin；否则返回 `403 forbidden`。 |
| `require_admin_step_up` | 检查管理员敏感操作二次验证状态。 |
| `require_csrf` | 对写请求校验 CSRF token。 |

### 8.3 服务职责

`AuthService`：

- 注册。
- 登录。
- 创建 session。
- 刷新 session 活跃时间。
- 退出登录。
- 修改密码。
- 发起和完成密码重置。
- 撤销 session。

`UserService`：

- 当前用户资料查询。
- 当前用户资料更新。
- 当前用户 session 列表。
- 当前用户安全事件列表。
- 账号注销申请。

`AuthorizationService`：

- 资源归属检查。
- entitlement 检查。
- quota 检查入口。
- admin action policy。

`AdminUserService`：

- 用户列表。
- 用户详情。
- 禁用/启用用户。
- 管理员配额调整。
- 管理员权益覆盖。

`AuditService`：

- 管理员操作审计。
- 安全事件记录。
- 审计列表查询。

## 9. API 设计草案

本节是设计草案。进入实现后，必须同步生成正式接口文档到 `docs/api/`。

### 9.1 认证 API

#### `POST /api/auth/register`

权限要求：无需登录。

请求体：

```json
{
  "email": "creator@example.com",
  "password": "correct-horse-battery-staple",
  "display_name": "内容创作者"
}
```

行为：

- 创建 `users` 记录。
- 初始化 Free 订阅快照。
- 初始化默认权益和当月配额。
- 创建登录 session。
- 返回当前用户摘要。

常见错误：

- `email_already_registered`
- `password_too_weak`
- `csrf_failed`

#### `POST /api/auth/login`

权限要求：无需登录。

请求体：

```json
{
  "email": "creator@example.com",
  "password": "correct-horse-battery-staple"
}
```

行为：

- 校验账号和密码。
- 检查 `status`、`locked_until`。
- 登录成功后创建 session，设置 session cookie。
- 写入 `user_security_events`。

错误响应不暴露邮箱是否存在。

#### `POST /api/auth/logout`

权限要求：需要登录。

行为：

- 撤销当前 session。
- 清理 session cookie。
- 写入 `logout` 安全事件。

#### `GET /api/auth/session`

权限要求：可匿名访问。

登录时返回：

```json
{
  "authenticated": true,
  "user": {
    "id": "user_123",
    "email": "creator@example.com",
    "display_name": "内容创作者",
    "role": "user",
    "status": "active"
  },
  "subscription": {
    "plan": "free",
    "status": "active"
  },
  "entitlements": ["basic_export", "pexels_search"],
  "csrf_token": "csrf_..."
}
```

未登录时返回：

```json
{
  "authenticated": false
}
```

### 9.2 当前用户 API

#### `GET /api/me`

权限要求：需要登录。

返回当前用户资料、订阅摘要、权益摘要和配额摘要。

#### `PATCH /api/me`

权限要求：需要登录。

可更新：

- `display_name`
- `avatar_url`
- `locale`
- `timezone`

不可更新：

- `email`
- `role`
- `status`
- `plan`
- `quota`

#### `POST /api/me/change-password`

权限要求：需要登录。

行为：

- 校验当前密码。
- 更新密码 hash。
- 撤销其他 session。
- 写入安全事件。

#### `GET /api/me/sessions`

权限要求：需要登录。

返回当前用户 active sessions 列表，只返回脱敏信息。

#### `DELETE /api/me/sessions/{session_id}`

权限要求：需要登录且 session 属于当前用户。

撤销指定 session。

### 9.3 管理员 API

所有 `/api/admin/*` 接口权限要求：

- 需要登录。
- 当前用户 `role == admin`。
- 当前用户 `status == active`。
- 敏感写操作需要 CSRF 和必要时 step-up。

#### `GET /api/admin/users`

查询用户列表。

支持筛选：

- `keyword`
- `role`
- `status`
- `plan`
- `created_from`
- `created_to`

返回字段需要脱敏，不返回 `password_hash`、session token、完整 IP 等敏感字段。

#### `GET /api/admin/users/{user_id}`

查看用户详情。

包含：

- 基础资料。
- 订阅摘要。
- 配额摘要。
- 最近任务摘要。
- 最近安全事件摘要。

默认不返回文章正文全文。

#### `POST /api/admin/users/{user_id}/disable`

禁用用户。

请求体：

```json
{
  "reason": "异常用量，需要人工复核"
}
```

行为：

- 将用户状态改为 `disabled`。
- 撤销该用户所有 active sessions。
- 写入 `admin_audit_logs`。

限制：

- 不能禁用自己。
- 不能禁用最后一个 active admin。

#### `POST /api/admin/users/{user_id}/enable`

恢复用户。

请求体：

```json
{
  "reason": "复核通过"
}
```

行为：

- 将用户状态改为 `active`。
- 写入 `admin_audit_logs`。

#### `POST /api/admin/users/{user_id}/quota-adjustments`

管理员补偿或扣减配额。

请求体：

```json
{
  "quota_type": "article_generation",
  "amount": 3,
  "reason": "生成失败后的人工补偿"
}
```

行为：

- 更新 `quota_balances`。
- 写入 `quota_transactions`。
- 写入 `admin_audit_logs`。

### 9.4 错误结构

沿用当前业务错误风格：

```json
{
  "code": "forbidden",
  "detail": "当前账号没有访问管理后台的权限。"
}
```

常见错误码：

| code | HTTP | 说明 |
| --- | --- | --- |
| `unauthenticated` | 401 | 未登录或 session 无效。 |
| `session_expired` | 401 | session 已过期。 |
| `csrf_failed` | 403 | CSRF 校验失败。 |
| `forbidden` | 403 | 当前用户无权限。 |
| `account_disabled` | 403 | 账号被禁用。 |
| `resource_not_found` | 404 | 资源不存在或无权访问。 |
| `email_already_registered` | 409 | 邮箱已注册。 |
| `password_too_weak` | 422 | 密码不符合规则。 |
| `last_admin_guard` | 409 | 操作会导致没有可用管理员。 |
| `quota_insufficient` | 402 或 403 | 配额不足。 |

## 10. 与现有创作链路的集成

### 10.1 替换开发用户占位

当前 `get_current_user()` 返回固定开发用户。用户模块落地后：

- 所有创作任务 API 通过真实 session 获取 `current_user`。
- 测试环境可以通过 dependency override 注入测试用户。
- 不再在业务服务里自动创建 `user_dev`。

### 10.2 文章和任务访问控制

普通用户访问文章、任务、素材和事件流时，必须使用资源归属查询：

```text
resource.user_id == current_user.id
```

管理员查看跨用户任务必须走 `/api/admin/runs`，不复用普通用户任务详情接口绕过归属判断。

### 10.3 创建任务前置检查

`POST /api/articles/runs` 在创建任务前必须检查：

- 当前用户已登录。
- 当前用户状态为 `active`。
- 当前订阅状态可用。
- 文章生成配额充足。
- 请求中的 `visual_preference` 与权益匹配。
- 高成本能力如 `nano_banana` 有 entitlement 和额度。

检查通过后才允许创建 `articles` 和 `article_runs`，避免失败任务污染用户数据。

### 10.4 SSE 事件流

`GET /api/articles/runs/{run_id}/events` 使用同一 session 鉴权。

普通用户只能订阅自己的 run。管理员如需查看事件，应使用独立后台事件接口，例如：

```text
GET /api/admin/runs/{run_id}/events
```

后台事件接口必须写入访问审计，尤其当事件 data 中包含用户输入、标题、大纲或正文摘要时。

## 11. 与会员和 Stripe 的集成

### 11.1 注册初始化

注册成功后创建：

- `users`
- Free `subscriptions` 内部快照。
- 默认 `user_entitlements`。
- 当月 `quota_balances`。

初始化过程需要事务包裹，任何一步失败都应回滚。

### 11.2 Checkout

`POST /api/billing/checkout-session` 必须：

- 需要登录。
- 使用当前用户 ID 绑定 Stripe customer。
- 将内部 `user_id` 写入 Stripe metadata。
- 返回短期 Checkout URL。

### 11.3 Customer Portal

`POST /api/billing/portal-session` 必须：

- 需要登录。
- 使用当前用户绑定的 `stripe_customer_id`。
- 返回 Stripe portal 短期 URL。

用户在 portal 中升级、降级、取消订阅后，平台内部状态以 webhook 同步结果为准。

### 11.4 Webhook

`POST /api/billing/webhook/stripe` 不使用用户 session，而使用 Stripe 签名校验。

处理原则：

- 保存 Stripe event ID。
- 同一 event ID 只处理一次。
- 订阅状态以 Stripe object 为准。
- `invoice.paid` 刷新周期配额。
- `customer.subscription.updated` 同步计划和状态。
- `customer.subscription.deleted` 降级或取消权益。
- `entitlements.active_entitlement_summary.updated` 同步 feature entitlement。

webhook 不应信任前端传入的用户 ID，应通过 Stripe customer、subscription、metadata 和内部绑定关系查找用户。

## 12. 管理后台设计

### 12.1 页面结构

建议后台拆分为：

- `/admin/overview`：全站指标。
- `/admin/users`：用户列表。
- `/admin/users/:userId`：用户详情。
- `/admin/subscriptions`：订阅列表。
- `/admin/quotas`：配额和补偿记录。
- `/admin/runs`：创作任务列表。
- `/admin/agent-metrics`：智能体指标。
- `/admin/audit-logs`：管理员审计日志。

### 12.2 用户列表

列表字段：

- 邮箱。
- 显示名。
- 角色。
- 状态。
- 会员计划。
- 订阅状态。
- 当月文章用量。
- 注册时间。
- 最近登录时间。

操作：

- 查看详情。
- 禁用。
- 启用。
- 添加运营备注。

### 12.3 用户详情

详情区域：

- 基础资料。
- 账号安全状态。
- 订阅与权益。
- 配额余额。
- 最近创作任务。
- 最近安全事件。
- 管理员审计记录。

正文内容默认不展示。若未来需要管理员排障查看内容，应单独提供“查看用户内容”操作，并要求：

- 填写访问原因。
- step-up 验证。
- 写入审计日志。
- 只展示必要片段或摘要。

### 12.4 管理员安全保护

- 后台入口前后端都要检查 admin。
- 敏感操作需要二次确认。
- 高风险操作需要 step-up。
- 管理员不能禁用自己。
- 系统必须保留至少一个 active admin。
- 管理员操作必须写审计。

## 13. 前端设计

### 13.1 Store

新增 `authStore`：

| 状态 | 说明 |
| --- | --- |
| `initialized` | 是否已完成 session 初始化。 |
| `authenticated` | 是否登录。 |
| `currentUser` | 当前用户摘要。 |
| `subscription` | 当前订阅摘要。 |
| `entitlements` | 当前权益 key 列表。 |
| `quotaSummary` | 当前配额摘要。 |
| `csrfToken` | CSRF token。 |

行为：

- 应用启动时调用 `/api/auth/session`。
- 写请求自动带 `X-CSRF-Token`。
- `401` 时清理本地用户态并跳转登录。
- `403 account_disabled` 时显示账号禁用提示。

### 13.2 路由守卫

路由分组：

| 路由 | 要求 |
| --- | --- |
| `/login`、`/register` | 未登录或允许已登录重定向。 |
| `/articles`、`/workspace`、`/editor`、`/billing`、`/settings` | 需要登录。 |
| `/admin`、`/admin/*` | 需要登录且 `role == admin`。 |

前端守卫只负责体验。后端必须重复校验权限。

### 13.3 页面调整

`AuthView`：

- 从开发占位登录替换为真实登录/注册表单。
- 登录成功后进入文章库。

`SettingsView`：

- 个人资料。
- 安全设置。
- 登录设备。
- 账号注销入口。

`BillingView`：

- 当前计划。
- 配额使用。
- 购买/升级入口。
- Customer Portal 入口。

`AdminView`：

- 从开发数据替换为真实后台概览。
- 后续拆分用户、订阅、任务、审计页面。

## 14. 安全与隐私要求

### 14.1 敏感数据

禁止返回或记录：

- `password_hash`
- session token 明文。
- password reset token 明文。
- 完整 IP。
- 未脱敏的支付方式信息。
- Stripe webhook secret。

日志中只能记录脱敏摘要和必要 ID。

### 14.2 登录风控

首版建议：

- 同一邮箱连续失败达到阈值后短时锁定。
- 同一 IP 高频登录失败进入限流。
- 密码重置请求限流。
- 注册接口限流。
- 管理员登录失败写安全事件。

### 14.3 用户内容隐私

普通用户内容包括选题、标题、大纲、正文、素材 prompt 和生成图片，均应视为用户私有内容。

管理员后台默认展示元数据、摘要和错误信息，不默认展示完整正文。任何查看用户内容的能力都必须独立设计、审计和最小化展示。

## 15. 观测与审计

### 15.1 用户安全事件

记录：

- 注册成功。
- 登录成功。
- 登录失败。
- 退出登录。
- 密码修改。
- 密码重置申请。
- 密码重置成功。
- session 撤销。
- 账号禁用。
- 账号启用。

### 15.2 管理员审计事件

记录：

- 查看用户详情。
- 禁用用户。
- 启用用户。
- 调整配额。
- 调整内部权益。
- 查看敏感内容。
- 导出后台数据。

### 15.3 指标

后台和监控可统计：

- 注册用户数。
- 活跃用户数。
- 登录成功率。
- 登录失败率。
- 禁用用户数。
- Free/Pro/Premium 分布。
- 订阅状态分布。
- 配额耗尽用户数。
- 管理员操作次数。

## 16. 实施计划

### 阶段 1：认证基础

- 新增用户模块迁移。
- 实现密码哈希和 session cookie。
- 实现注册、登录、退出、session 查询。
- 替换 `get_current_user()` 开发占位。
- 补充认证 API 文档。
- 补充后端测试。

验收：

- 未登录访问创作任务返回 `401`。
- 登录后可创建自己的任务。
- 用户 A 无法访问用户 B 的任务。
- 退出后 session 失效。

### 阶段 2：当前用户与前端登录态

- 新增 `/api/me`、资料更新、修改密码、session 管理。
- 前端新增 `authStore`。
- 前端接入真实登录、注册、退出。
- 路由守卫接入登录态。

验收：

- 刷新页面后可恢复登录态。
- `401` 自动回到登录页。
- 修改密码后其他 session 失效。

### 阶段 3：管理员后台

- 新增 admin dependency。
- 实现用户列表和用户详情。
- 实现禁用/启用用户。
- 实现审计日志。
- 前端后台接真实接口。

验收：

- 普通用户访问 `/api/admin/users` 返回 `403`。
- 管理员可以查看用户列表。
- 禁用用户后该用户无法继续登录或调用 API。
- 管理员操作写入审计。

### 阶段 4：会员权益与配额闭环

- 注册初始化 Free 订阅和配额。
- 接入 `/api/me/entitlements` 或合并到 `/api/me`。
- 创建任务前置配额检查。
- 接入 Stripe Checkout、Portal、webhook 和 Entitlements 同步。

验收：

- 免费用户配额不足时无法创建任务。
- 订阅升级后权益和配额刷新。
- webhook 重放不重复扣减或重复刷新。

## 17. 测试策略

### 17.1 后端测试

必须覆盖：

- 注册成功。
- 重复邮箱注册失败。
- 登录成功。
- 密码错误登录失败。
- disabled 用户登录失败。
- session 过期。
- CSRF 失败。
- 普通用户只能访问自己的 run。
- 普通用户访问 admin API 返回 `403`。
- 管理员查看用户列表成功。
- 管理员禁用用户并撤销 session。
- 禁用最后一个 active admin 被拒绝。
- 配额初始化幂等。

### 17.2 前端测试

建议覆盖：

- 登录表单校验。
- 注册表单校验。
- 路由守卫。
- `authStore` session 初始化。
- `401` 响应处理。
- admin 菜单只对管理员展示。

### 17.3 联调验证

- 浏览器注册、登录、刷新页面、退出。
- 登录后创建文章任务。
- 切换另一个用户验证无法访问前一个用户任务。
- 管理员登录后台，禁用用户，再验证被禁用用户无法继续访问。
- Stripe webhook 使用测试事件验证幂等处理。

## 18. 风险与取舍

### 18.1 Cookie 会话需要 CSRF 防护

选择 cookie 会话后，必须实现 CSRF 校验。不能只依赖 `SameSite`，因为不同浏览器、跨站跳转和未来部署形态可能引入边界差异。

### 18.2 管理员权限不宜过宽

首版可以只有 `admin` 一个角色，但实现上必须把敏感操作封装成独立 service 和 audit action。否则后续拆分运营、客服、财务角色时会形成大范围重构。

### 18.3 用户内容隐私

管理后台需要排障能力，但不应默认暴露用户正文全文。首版先以任务状态、错误码、智能体摘要和日志为主，完整内容查看能力后置。

### 18.4 Stripe 与内部权益最终一致

Stripe webhook 可能延迟或重复投递。内部订阅和权益状态应设计为最终一致，并通过 event id 幂等、customer/subscription 映射和后台修复工具降低风险。

## 19. 未决问题

- 是否要求注册后必须验证邮箱才能创作？
- Free 用户注册后是否立即赠送首月完整额度，还是按自然月额度？
- 管理员 step-up 使用重新输入密码，还是后续接入 TOTP？
- 用户注销后文章和素材保留多久，是否支持用户导出全部数据？
- 管理员是否允许查看用户正文全文；如果允许，需要单独设计审批和审计规则。

## 20. 参考资料

- FastAPI 官方文档：OAuth2 with Password (and hashing), Bearer with JWT tokens，https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/
- FastAPI 官方文档：Simple OAuth2 with Password and Bearer，https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/
- OWASP Authorization Cheat Sheet，https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
- OWASP Session Management Cheat Sheet，https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
- OWASP Cross-Site Request Forgery Prevention Cheat Sheet，https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
- Stripe Billing Subscriptions Webhooks，https://docs.stripe.com/billing/subscriptions/webhooks
- Stripe Customer Portal，https://docs.stripe.com/customer-management/integrate-customer-portal
- Stripe Entitlements API，https://docs.stripe.com/api/entitlements/active-entitlement

## 21. 结论

首版用户模块建议采用：

- 服务端 session cookie 作为浏览器主登录态。
- FastAPI dependency 链集中处理认证、账号状态和管理员权限。
- 普通用户接口强制资源归属查询。
- 管理员能力独立放在 `/api/admin/*` 并写审计。
- 注册、订阅、权益和配额初始化放入同一用户生命周期。
- Stripe 只作为支付和订阅事实来源，内部保存可查询、可审计的会员快照。

该设计能够在不引入过重 IAM 系统的前提下，满足首版个人创作者产品、会员商业化和基础管理后台的需求，并为后续团队版、细分管理员角色和更复杂合规能力保留扩展空间。
