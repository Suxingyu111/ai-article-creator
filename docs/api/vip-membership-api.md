# VIP 会员体系接口文档

## 文档状态

- 状态：Approved
- 创建日期：2026-05-21
- 适用范围：会员快照、VIP 计划、Stripe Checkout、支付记录、Stripe Customer Portal、Stripe webhook、管理员会员授权与撤销

## 1. 通用规则

- 浏览器端普通接口使用 session cookie 鉴权。
- 除 Stripe webhook 外，所有 `POST` 接口都需要 `X-CSRF-Token`。
- 普通用户只能读取自己的会员状态和创建自己的支付会话。
- 管理员接口需要 `role=admin`。
- Stripe webhook 不使用用户 session，而使用 `Stripe-Signature` 与 `STRIPE_WEBHOOK_SECRET` 校验。
- 管理员用户在会员策略中实时豁免会员和额度限制，但仍需要登录且账号状态为 `active`。

## 2. 获取当前会员快照

```http
GET /api/billing/membership
```

权限：

- 登录用户。

成功响应：

```json
{
  "tier": "vip",
  "plan": "vip",
  "billing_cycle": "yearly",
  "status": "active",
  "unlimited_usage": true,
  "current_period_end": "2027-05-21T00:00:00Z",
  "source": "stripe_subscription",
  "entitlements": ["advanced_export", "ai_image_generation", "stock_search"],
  "allowed_providers": ["pexels", "unsplash", "pixabay", "openverse", "nano_banana", "openai_image", "mermaid", "iconify", "local_meme_template", "imgflip", "giphy", "bing_meme", "svg"],
  "quotas": {
    "article_generation": {
      "mode": "unlimited",
      "period": "2026-05",
      "used_value": 12
    }
  }
}
```

免费用户响应差异：

```json
{
  "tier": "free",
  "plan": "free",
  "billing_cycle": null,
  "status": "active",
  "unlimited_usage": false,
  "source": "free",
  "allowed_providers": ["svg", "mermaid", "iconify", "openverse", "pexels"],
  "quotas": {
    "article_generation": {
      "mode": "limited",
      "period": "2026-05",
      "limit_value": 5,
      "used_value": 1,
      "remaining_value": 4
    }
  }
}
```

前端 TypeScript 建议：

```ts
type BillingCycle = 'monthly' | 'yearly' | 'lifetime'
type MembershipTier = 'free' | 'vip' | 'admin'

interface MembershipQuotaSnapshot {
  mode: 'limited' | 'unlimited'
  period?: string | null
  limit_value?: number | null
  used_value: number
  remaining_value?: number | null
}

interface MembershipSnapshot {
  tier: MembershipTier
  plan: 'free' | 'vip'
  billing_cycle?: BillingCycle | null
  status: string
  unlimited_usage: boolean
  current_period_end?: string | null
  source: string
  entitlements: string[]
  allowed_providers: string[]
  quotas: Record<string, MembershipQuotaSnapshot>
}
```

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 401 | `unauthenticated` | 未登录。 |
| 403 | `account_disabled` | 账号不可用。 |

## 3. 获取 VIP 计划

```http
GET /api/billing/plans
```

权限：

- 登录用户。

成功响应：

```json
{
  "plans": [
    {
      "plan": "vip",
      "billing_cycle": "monthly",
      "name": "VIP 月度",
      "amount": 1900,
      "currency": "usd",
      "mode": "subscription",
      "features": ["不限文章生成", "全部图片来源", "AI 生图和高级导出"]
    }
  ]
}
```

前端 TypeScript 建议：

```ts
interface BillingPlan {
  plan: 'vip'
  billing_cycle: 'monthly' | 'yearly' | 'lifetime'
  name: string
  amount: number
  currency: string
  mode: 'subscription' | 'payment'
  features: string[]
}
```

## 4. 创建 Stripe Checkout Session

```http
POST /api/billing/checkout-sessions
```

权限：

- 登录用户。
- 需要 CSRF。

请求体：

```json
{
  "plan": "vip",
  "billing_cycle": "monthly"
}
```

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `plan` | `"vip"` | 是 | 当前只支持 VIP。 |
| `billing_cycle` | `"monthly" \| "yearly" \| "lifetime"` | 是 | 月度、年度或永久会员。 |

成功响应：

```json
{
  "checkout_url": "https://checkout.stripe.com/...",
  "session_id": "cs_test_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC20260521A1B2C3D4"
}
```

特殊行为：

- `monthly` 和 `yearly` 使用 Stripe Checkout `mode=subscription`。
- `lifetime` 使用 Stripe Checkout `mode=payment`。
- 后端会创建或复用 Stripe Customer。
- 后端会先创建 `payment_records`，再创建 Stripe Checkout Session。
- 后端会把 `user_id`、`payment_record_id`、`order_no`、`plan`、`billing_cycle` 写入 session metadata。
- 创建 Stripe Checkout Session 时使用 `checkout:{payment_record_id}` 作为 Stripe idempotency key。

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 403 | `csrf_failed` | CSRF 校验失败。 |
| 422 | `invalid_billing_cycle` | 请求周期非法。 |
| 503 | `stripe_not_configured` | Stripe secret key 或 price 未配置。 |

## 5. 查询 Checkout 状态

```http
GET /api/billing/checkout-sessions/{session_id}/status
```

权限：

- 登录用户。
- 只能查询自己的 Checkout Session。

成功响应：

```json
{
  "session_id": "cs_test_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC20260521A1B2C3D4",
  "status": "active",
  "fulfillment_status": "fulfilled",
  "membership": {
    "tier": "vip",
    "plan": "vip",
    "billing_cycle": "yearly",
    "status": "active",
    "unlimited_usage": true,
    "source": "stripe_subscription",
    "entitlements": [],
    "allowed_providers": [],
    "quotas": {}
  }
}
```

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 404 | `payment_record_not_found` | 支付记录不存在，或不属于当前用户。 |

## 6. 查询支付记录

```http
GET /api/billing/payment-records
GET /api/billing/payment-records/{payment_record_id}
```

权限：

- 登录用户。
- 普通用户只能查看自己的支付记录。

列表成功响应：

```json
{
  "items": [
    {
      "id": "pay_123",
      "order_no": "AIAC20260521A1B2C3D4",
      "plan": "vip",
      "billing_cycle": "yearly",
      "mode": "subscription",
      "status": "active",
      "fulfillment_status": "fulfilled",
      "amount_total": 19000,
      "currency": "usd",
      "period_start": "2026-05-21T00:00:00Z",
      "period_end": "2027-05-21T00:00:00Z",
      "paid_at": "2026-05-21T00:00:10Z",
      "hosted_invoice_url": "https://invoice.stripe.com/...",
      "invoice_pdf": "https://pay.stripe.com/invoice/..."
    }
  ],
  "next_cursor": null
}
```

支付状态：

| status | 说明 |
| --- | --- |
| `created` | 内部支付记录已创建。 |
| `open` | Checkout 已创建，等待用户支付。 |
| `paid` | Stripe 已确认支付。 |
| `active` | 支付已完成且会员权益已开通。 |
| `past_due` | 订阅付款异常。 |
| `failed` | 支付失败。 |
| `canceled` | 支付或订阅已取消。 |
| `expired` | Checkout 或订阅已过期。 |
| `refunded` | 已退款。 |
| `disputed` | 争议处理中。 |

履约状态：

| fulfillment_status | 说明 |
| --- | --- |
| `pending` | 等待 webhook 履约。 |
| `fulfilled` | 已完成会员开通或周期刷新。 |
| `failed` | 履约失败。 |
| `reverted` | 已因退款或争议回滚。 |
| `ignored` | 不需要履约。 |

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 404 | `payment_record_not_found` | 支付记录不存在，或不属于当前用户。 |

## 7. 创建 Stripe Customer Portal Session

```http
POST /api/billing/customer-portal-sessions
```

权限：

- 登录用户。
- 需要 CSRF。

请求体：

无。

成功响应：

```json
{
  "portal_url": "https://billing.stripe.com/...",
  "session_id": "bps_test_123"
}
```

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 409 | `stripe_customer_missing` | 当前用户还没有 Stripe customer。 |
| 503 | `stripe_not_configured` | Stripe secret key 未配置。 |

## 8. Stripe Webhook

```http
POST /api/billing/stripe/webhook
```

权限：

- 不使用用户登录态。
- 必须有 `Stripe-Signature` header。
- 必须配置 `STRIPE_WEBHOOK_SECRET`。

请求体：

- Stripe 原始 webhook payload。

成功响应：

```json
{
  "received": true,
  "duplicate": false,
  "event_id": "evt_123",
  "event_type": "checkout.session.completed"
}
```

重复事件响应：

```json
{
  "received": true,
  "duplicate": true,
  "event_id": "evt_123",
  "event_type": "checkout.session.completed"
}
```

已处理事件：

| Stripe event | 行为 |
| --- | --- |
| `checkout.session.completed` | 更新 `payment_records`；创建或更新 VIP 订阅；永久会员创建 `membership_grants`。 |
| `checkout.session.async_payment_succeeded` | 按 Checkout 成功逻辑履约。 |
| `checkout.session.async_payment_failed` | 标记支付失败，不开通会员。 |
| `checkout.session.expired` | 标记支付会话过期。 |
| `customer.subscription.created` | 创建或更新订阅记录。 |
| `customer.subscription.updated` | 同步状态、周期和取消标记。 |
| `customer.subscription.deleted` | 标记订阅取消。 |
| `invoice.paid` | 创建或更新续费支付记录，标记订阅 active。 |
| `invoice.payment_failed` | 创建或更新失败支付记录，标记订阅 past_due。 |
| `charge.refunded` / `refund.created` / `charge.dispute.created` | 标记退款或争议，尝试撤销对应永久会员授权。 |
| `entitlements.active_entitlement_summary.updated` | 同步 Stripe entitlement lookup key 到内部权益。 |

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 400 | `stripe_signature_missing` | 缺少 Stripe 签名。 |
| 400 | `stripe_signature_invalid` | 签名校验失败。 |
| 503 | `stripe_not_configured` | webhook secret 未配置。 |

## 9. 管理员授予会员

```http
POST /api/admin/users/{user_id}/membership-grants
```

权限：

- 管理员。
- 需要 CSRF。

请求体：

```json
{
  "plan": "vip",
  "billing_cycle": "lifetime",
  "ends_at": null,
  "reason": "早期种子用户永久会员"
}
```

成功响应：

```json
{
  "user_id": "user_123",
  "grant": {
    "id": "grant_123",
    "user_id": "user_123",
    "plan": "vip",
    "billing_cycle": "lifetime",
    "source": "admin_grant",
    "starts_at": "2026-05-21T00:00:00Z",
    "ends_at": null,
    "revoked_at": null
  },
  "membership": {
    "tier": "vip",
    "plan": "vip",
    "billing_cycle": "lifetime",
    "unlimited_usage": true
  }
}
```

特殊行为：

- 写入 `membership_grants`。
- 写入 `admin_audit_logs`，action 为 `membership.grant`。
- 用户立即获得 VIP 权益。

## 10. 管理员撤销会员授权

```http
POST /api/admin/users/{user_id}/membership-grants/{grant_id}/revoke
```

权限：

- 管理员。
- 需要 CSRF。

请求体：

```json
{
  "reason": "退款后撤销永久会员"
}
```

成功响应：

```json
{
  "user_id": "user_123",
  "grant": {
    "id": "grant_123",
    "revoked_at": "2026-05-21T00:00:00Z",
    "revoked_reason": "退款后撤销永久会员"
  },
  "membership": {
    "tier": "free",
    "plan": "free",
    "unlimited_usage": false
  }
}
```

特殊行为：

- 写入 `admin_audit_logs`，action 为 `membership.revoke`。
- 撤销后会员上下文重新计算；如果用户仍有其他有效订阅或授权，则不会回退到 free。

## 11. 创作任务会员行为

`POST /api/articles/runs` 在创建任务前新增会员策略判断：

- 免费用户只能使用 `FREE_ALLOWED_IMAGE_PROVIDERS` 中的图片来源。
- 免费用户创建任务扣减 `article_generation`。
- VIP 用户可使用 `VIP_ALLOWED_IMAGE_PROVIDERS` 中的全部来源，不扣文章生成额度。
- 管理员可使用全部来源，不扣文章生成额度。
- 非管理员用户会受到系统级并发保护；免费用户默认最多 1 个进行中任务，VIP 使用 `VIP_MAX_CONCURRENT_RUNS`。
- 任务会写入 `input_json.membership_limits.max_asset_slots`，后续配图方案、人工确认和配图生成按会员上限执行。
- 任务 `input_json.membership` 会保存创建时会员快照，便于审计和执行中状态变化处理。

常见错误：

| HTTP | code | 说明 |
| --- | --- | --- |
| 403 | `feature_forbidden` | 当前会员不允许使用请求中的 provider。 |
| 403 | `quota_insufficient` | 免费用户文章生成额度不足。 |
| 429 | `membership_concurrent_run_limit` | 同时进行的任务达到会员保护上限。 |

## 12. AI 编辑助手和素材调整会员行为

AI 编辑助手接口：

```http
POST /api/articles/{article_id}/assistant-actions
```

会员规则：

- 需要 `ai_edit_assistant` 权益。
- 免费用户默认不开放，返回 `403 feature_forbidden`。
- VIP 和管理员可使用；系统写入 `membership_usage_events`，`usage_type=ai_edit_assistant`。

素材调整接口：

```http
POST /api/assets/{asset_id}/revise
POST /api/assets/{asset_id}/move
POST /api/assets/{asset_id}/detach
```

会员规则：

- `move` 和 `detach` 属于排版操作，不消耗会员权益。
- `replace_search` 和 `change_provider` 会校验目标 provider 是否在当前会员允许范围内。
- `regenerate` 会按目标 provider 校验权益和用量：`svg`、`mermaid`、`iconify` 等低成本/本地生成来源不需要 `ai_image_generation`；目标 provider 为 `nano_banana`、`openai_image` 等 AI 生图来源时才需要 `ai_image_generation`。
- `edit_image` 需要 `ai_image_generation` 权益。
- 第三方图库素材仍禁止直接 `edit_image`，返回 `asset_revision_license_restricted`。
- 成功调用图库、AI 生图或表情包 provider 后会写入额度扣减或 VIP/管理员用量记录。
- 当素材调整请求携带当前 `version_id` 时，`replace_search`、`regenerate`、`change_provider` 和 `detach` 会创建新的文章版本并更新 `Article.current_version_id`。这一步不额外消耗文章生成额度；会员校验仍只按素材目标 provider 和动作类型执行。

## 13. 管理员查看会员用量

```http
GET /api/admin/membership-usage
```

权限：

- 管理员。

成功响应：

```json
{
  "summary": [
    {
      "membership_tier": "vip",
      "usage_type": "ai_image_generation",
      "provider": "nano_banana",
      "amount": 3,
      "estimated_cost_usd": null
    }
  ],
  "recent_events": [
    {
      "id": "usage_123",
      "user_id": "user_123",
      "membership_tier": "vip",
      "usage_type": "article_generation",
      "provider": null,
      "run_id": "run_123",
      "amount": 1,
      "created_at": "2026-05-21T00:00:00Z"
    }
  ]
}
```

前端 TypeScript 建议：

```ts
interface AdminMembershipUsageSummaryItem {
  membership_tier: string
  usage_type: string
  provider?: string | null
  amount: number
  estimated_cost_usd?: number | null
}
```

## 14. 管理员查看 Stripe Webhook 失败

```http
GET /api/admin/stripe/webhook-failures
```

权限：

- 管理员。

成功响应：

```json
{
  "items": [
    {
      "id": "evt_123",
      "event_type": "checkout.session.completed",
      "error_message": "用户不存在。",
      "created_at": "2026-05-21T00:00:00Z",
      "updated_at": "2026-05-21T00:00:01Z"
    }
  ],
  "total": 1
}
```
