# 用户模块接口文档

更新时间：2026-05-19

本文档记录用户模块当前已实现的认证、当前用户、管理员和创作任务鉴权行为。浏览器登录态采用服务端 session cookie，写请求需要 `X-CSRF-Token`。

## 通用认证规则

- Session cookie：`aiac_session`，`HttpOnly`，本地开发默认未启用 `Secure`，生产环境应通过 `COOKIE_SECURE=true` 启用。
- CSRF cookie：`aiac_csrf`，前端读取后在写请求头中发送 `X-CSRF-Token`。
- 写请求范围：`POST`、`PATCH`、`DELETE` 等会改变状态的接口。
- 未登录返回 `401 unauthenticated`。
- 登录过期返回 `401 session_expired`。
- CSRF 失败返回 `403 csrf_failed`。
- 普通用户访问后台返回 `403 forbidden`。

错误结构：

```json
{
  "code": "unauthenticated",
  "detail": "请先登录。"
}
```

## 认证接口

### `POST /api/auth/register`

权限要求：无需登录。

请求体：

```json
{
  "email": "creator@example.com",
  "password": "correct-horse-battery-staple",
  "display_name": "内容创作者"
}
```

字段规则：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `email` | string | 是 | 邮箱，最长 255。 |
| `password` | string | 是 | 密码，8 到 128 位。 |
| `display_name` | string/null | 否 | 显示名称，最长 120。 |

成功响应：`201 Created`

```json
{
  "authenticated": true,
  "user": {
    "id": "user_123",
    "email": "creator@example.com",
    "display_name": "内容创作者",
    "role": "user",
    "status": "active",
    "avatar_url": null,
    "locale": "zh-CN",
    "timezone": "Asia/Shanghai",
    "created_at": "2026-05-19T00:00:00Z",
    "last_login_at": "2026-05-19T00:00:00Z"
  },
  "subscription": {
    "plan": "free",
    "status": "active",
    "current_period_start": null,
    "current_period_end": null
  },
  "entitlements": ["basic_export", "iconify", "mermaid", "pexels_search"],
  "quotas": {
    "article_generation": {
      "quota_type": "article_generation",
      "period": "2026-05",
      "limit_value": 5,
      "used_value": 0,
      "remaining_value": 5
    }
  },
  "csrf_token": "csrf_token"
}
```

行为说明：

- 注册成功后创建 `users`、Free `subscriptions`、默认 `user_entitlements` 和当月 `quota_balances`。
- 返回并设置 session cookie 和 CSRF cookie。
- 本地开发默认 `admin@example.com` 注册为管理员，生产环境应通过 `BOOTSTRAP_ADMIN_EMAIL` 控制或关闭。

错误响应：

- `409 email_already_registered`：邮箱已注册。

### `POST /api/auth/login`

权限要求：无需登录。

请求体：

```json
{
  "email": "creator@example.com",
  "password": "correct-horse-battery-staple"
}
```

成功响应：同注册响应。

错误响应：

- `401 invalid_credentials`：账号或凭据不正确。
- `403 account_disabled`：账号被禁用。
- `403 account_locked`：账号临时锁定。

### `POST /api/auth/logout`

权限要求：需要登录，且需要 `X-CSRF-Token`。

成功响应：

```json
{
  "message": "已退出登录。"
}
```

行为说明：

- 撤销当前 session。
- 清除 session cookie 和 CSRF cookie。
- 写入用户安全事件。

### `GET /api/auth/session`

权限要求：可匿名访问。

成功响应：

- 已登录：返回当前用户、订阅、权益、配额摘要和可继续用于写请求的 `csrf_token`。
- 未登录：返回 `{ "authenticated": false }`。

特殊行为：

- 如果请求携带的 CSRF cookie 与当前 session 的 CSRF hash 匹配，响应中的 `csrf_token` 会复用该 cookie 值，便于刷新页面后继续创建文章、发起支付等写请求。
- 如果 CSRF cookie 缺失或与当前 session 不匹配，后端会轮换新的 CSRF token，更新当前 session 的 CSRF hash，并重新设置 `aiac_csrf` cookie。
- 该接口不会创建新的登录 session；session cookie 缺失、撤销或过期时仍返回未登录响应。

## 当前用户接口

### `GET /api/auth/me`

权限要求：需要登录。

响应结构同 `GET /api/auth/session` 的已登录响应。

### `PATCH /api/auth/me`

权限要求：需要登录，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "display_name": "新的显示名称",
  "avatar_url": null,
  "locale": "zh-CN",
  "timezone": "Asia/Shanghai"
}
```

成功响应：`UserSummary`。

不可通过该接口修改：

- `email`
- `role`
- `status`
- `subscription`
- `quota`

### `POST /api/auth/me/change-password`

权限要求：需要登录，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "current_password": "old-password",
  "new_password": "new-password"
}
```

成功响应：

```json
{
  "message": "密码已更新。"
}
```

行为说明：

- 校验当前密码。
- 更新密码 hash。
- 撤销其他 session。

### `GET /api/auth/me/sessions`

权限要求：需要登录。

成功响应：

```json
[
  {
    "id": "session_123",
    "created_at": "2026-05-19T00:00:00Z",
    "last_seen_at": "2026-05-19T00:10:00Z",
    "idle_expires_at": "2026-05-19T02:10:00Z",
    "absolute_expires_at": "2026-06-02T00:00:00Z",
    "current": true
  }
]
```

### `DELETE /api/auth/me/sessions/{session_id}`

权限要求：需要登录，且需要 `X-CSRF-Token`，只能撤销自己的 session。

成功响应：

```json
{
  "message": "登录设备已撤销。"
}
```

## 管理员接口

所有管理员接口都要求：

- 当前用户已登录。
- 当前用户 `role == admin`。
- 当前用户 `status == active`。
- 写操作需要 `X-CSRF-Token`。

### `GET /api/admin/users`

查看用户列表。

成功响应：

```json
{
  "items": [
    {
      "id": "user_123",
      "email": "creator@example.com",
      "display_name": "内容创作者",
      "role": "user",
      "status": "active",
      "subscription": {
        "plan": "free",
        "status": "active"
      },
      "quota_remaining": {
        "article_generation": 4
      }
    }
  ],
  "total": 1
}
```

### `GET /api/admin/users/{user_id}`

查看用户详情。

成功响应包含：

- 用户资料。
- 订阅摘要。
- 配额摘要。
- 权益 key 列表。
- 最近安全事件。

默认不返回用户文章正文全文。

### `POST /api/admin/users/{user_id}/disable`

禁用用户。

请求体：

```json
{
  "reason": "异常用量，需要人工复核"
}
```

行为说明：

- 用户状态改为 `disabled`。
- 撤销该用户所有 active sessions。
- 写入 `admin_audit_logs`。
- 不能禁用自己。
- 不能禁用最后一个 active admin。

### `POST /api/admin/users/{user_id}/enable`

恢复用户。

请求体：

```json
{
  "reason": "复核通过"
}
```

### `POST /api/admin/users/{user_id}/quota-adjustments`

管理员调整用户配额。

请求体：

```json
{
  "quota_type": "article_generation",
  "amount": 3,
  "reason": "生成失败后的人工补偿"
}
```

成功响应：

```json
{
  "user_id": "user_123",
  "balance": {
    "quota_type": "article_generation",
    "period": "2026-05",
    "limit_value": 8,
    "used_value": 0,
    "remaining_value": 8
  }
}
```

### `GET /api/admin/audit-logs`

查看管理员审计日志。

## 创作任务鉴权变化

创作任务接口现在不再使用固定开发用户，全部要求真实登录态。

### `POST /api/articles/runs`

权限要求：需要登录，且需要 `X-CSRF-Token`。

新增行为：

- 创建任务前检查用户状态。
- 检查 `visual_preference` 对应会员权益。
- 扣减 `article_generation` 配额。
- 写入 `quota_transactions`。

常见新增错误：

- `401 unauthenticated`：未登录。
- `403 csrf_failed`：CSRF 校验失败。
- `403 feature_forbidden`：当前会员不支持所选配图策略。
- `403 quota_insufficient`：文章生成额度不足。

### `GET /api/articles/runs/{run_id}`

权限要求：需要登录，只能访问自己的任务。

### `POST /api/articles/runs/{run_id}/cancel`

权限要求：需要登录，且需要 `X-CSRF-Token`，只能取消自己的任务。

### `GET /api/articles/runs/{run_id}/events`

权限要求：需要登录，只能订阅自己的任务事件。

## TypeScript 类型建议

前端已沉淀类型到：

- `frontend/src/types/auth.ts`
- `frontend/src/api/auth.ts`
- `frontend/src/api/admin.ts`
