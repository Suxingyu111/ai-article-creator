# Stripe 支付集成设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：Stripe Checkout Session、支付记录表、支付接口、Stripe Webhook、会员自动开通、前端 VIP 页面、支付状态反馈、历史订单页面
- 创建日期：2026-05-21
- 负责人：Codex
- 关联文档：
  - `docs/design/vip-membership-design.md`
  - `docs/api/vip-membership-api.md`
  - `docs/status/vip-membership-implementation-status.md`

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-21 | Review | 根据当前 VIP 会员体系和 Stripe 支付集成需求创建正式设计方案，覆盖支付记录、Webhook 幂等、自动开通会员和历史订单页面。 |
| v0.2 | 2026-05-21 | Approved | 用户明确要求根据当前设计方案文档实现全部功能，方案进入执行状态。 |

## 1. 背景

当前项目已经实现了 VIP 会员体系的首版设计与部分集成能力：

- 已有 `/billing` 会员中心入口。
- 已有 `GET /api/billing/membership` 会员快照接口。
- 已有 `POST /api/billing/checkout-sessions` 创建 Stripe Checkout Session。
- 已有 `POST /api/billing/customer-portal-sessions` 创建 Stripe Customer Portal Session。
- 已有 `POST /api/billing/stripe/webhook` 接收 Stripe Webhook。
- 已有 `subscriptions`、`membership_grants`、`membership_usage_events` 和 `stripe_events` 等会员与事件模型。
- 已有 `MembershipPolicyService` 将会员状态用于文章生成、图片来源、AI 编辑助手和素材调整等能力判断。

但当前实现仍缺少面向真实支付闭环需要的关键能力：

- 没有独立的用户支付记录表。
- 没有用户查看历史订单的接口和页面。
- Checkout 创建后缺少内部订单生命周期追踪。
- Webhook 幂等主要依赖 Stripe event id，业务层还需要按 Checkout Session、Invoice、PaymentIntent 等维度防重复履约。
- 支付成功返回页只跳回会员中心，缺少明确的状态反馈和轮询确认。
- 订阅续费、付款失败、退款、争议等事件需要沉淀为用户可见或后台可查的支付记录。

本方案在保留现有 VIP 会员体系的基础上，补齐 Stripe 支付记录、订单查询、Webhook 履约和前端状态反馈。

## 2. 设计依据

### 2.1 项目内依据

- `backend/app/services/billing.py` 已经负责 Checkout、Customer Portal 和 Stripe Webhook。
- `backend/app/models/billing.py` 已经包含 `Subscription`、`MembershipGrant` 和 `MembershipUsageEvent`。
- `backend/app/models/stripe.py` 已经包含 `StripeEvent`，用于保存 webhook event id、事件类型、原始 payload、处理状态和错误信息。
- `frontend/src/views/BillingView.vue` 已经展示 VIP 计划卡片、当前会员状态、图片来源权限和账单门户入口。
- `docs/design/vip-membership-design.md` 已经明确月度、年度、永久 VIP 的商业语义：
  - 月度和年度会员使用 Stripe Checkout `mode=subscription`。
  - 永久会员使用 Stripe Checkout `mode=payment`。
  - 会员最终权限以内表快照和 `MembershipPolicyService` 为准。

### 2.2 外部依据

本方案基于联网搜索和 Context7 查询到的 Stripe 当前文档：

- Stripe Checkout Session 支持通过 `line_items`、`mode`、`success_url`、`cancel_url`、`customer`、`client_reference_id` 和 `metadata` 创建托管支付页。
- Stripe Checkout 订阅模式使用 `mode=subscription`，一次性付款使用 `mode=payment`。
- Stripe 官方建议不要只依赖成功跳转页完成履约，真正开通服务应由 webhook fulfillment 触发。
- Stripe Webhook 签名验证必须使用原始 request body 和 `Stripe-Signature` header。
- Stripe Billing 订阅生命周期应重点处理 `checkout.session.completed`、`invoice.paid`、`invoice.payment_failed`、`customer.subscription.updated` 和 `customer.subscription.deleted`。
- Stripe API 支持 idempotency key，适合在创建 Checkout Session 等写操作时防止网络重试造成重复资源。
- `stripe-python` 新版推荐使用 `stripe.StripeClient`，并通过 `client.v1.*` namespace 调用 v1 API；webhook event 构造推荐使用 `client.construct_event(payload, sig_header, secret)`。
- Stripe Customer Portal 适合让用户自助管理支付方式、发票、订阅取消和账单信息。

参考链接：

- Stripe Checkout Session API：https://docs.stripe.com/api/checkout/sessions/create
- Stripe Checkout fulfillment：https://docs.stripe.com/checkout/fulfillment
- Stripe Webhook Python：https://docs.stripe.com/webhooks?lang=python
- Stripe Billing subscription webhooks：https://docs.stripe.com/billing/subscriptions/webhooks
- Stripe Idempotent requests：https://docs.stripe.com/api/idempotent_requests
- Stripe Customer Portal Sessions：https://docs.stripe.com/api/customer_portal/sessions/create
- stripe-python StripeClient migration：https://github.com/stripe/stripe-python/wiki/Migration-guide-for-v8-%28StripeClient%29
- stripe-python v1 namespace：https://github.com/stripe/stripe-python/wiki/v1-namespace-in-StripeClient

## 3. 目标与非目标

### 3.1 目标

- 打通真实 Stripe 支付闭环。
- 创建 Checkout Session 前生成内部支付记录。
- 用户可以在前端查看历史订单、支付状态、金额、周期、发票链接和账单门户入口。
- Webhook 通过签名验证、事件表和业务唯一键实现幂等处理。
- 支付成功后由 webhook 自动开通 VIP 会员。
- 订阅续费、付款失败、取消、退款和争议能正确同步到会员状态和支付记录。
- 支付成功返回页提供明确状态反馈，而不是让用户猜测是否开通成功。
- 保持现有 `MembershipPolicyService` 作为会员权益判断权威入口。

### 3.2 非目标

首批不包含以下能力：

- 多币种价格实验和地区化价格。
- 优惠券、促销码、折扣活动管理。
- 企业版团队账单、席位计费和组织发票。
- 复杂税务、会计科目、财务导出和收入确认报表。
- 后台人工退款操作。退款仍在 Stripe Dashboard 或 Customer Portal 流程中完成，本系统只同步结果。
- 用户在站内直接修改支付方式。此能力交给 Stripe Customer Portal。
- 自建支付表单或直接处理银行卡信息。所有敏感支付信息都由 Stripe 托管。

## 4. 总体架构

支付链路采用四层设计：

| 层级 | 责任 | 关键模块 |
| --- | --- | --- |
| Stripe 支付层 | 托管支付页、订阅、发票、退款、争议、账单门户 | Stripe Checkout、Billing、Customer Portal、Webhook |
| 内部支付记录层 | 保存用户可见订单、支付状态、金额、周期和 Stripe 对象映射 | `payment_records`、`BillingService` |
| 内部会员快照层 | 保存当前会员计划、订阅状态、永久授权和权益 | `subscriptions`、`membership_grants`、`user_entitlements` |
| 业务鉴权层 | 在创作、图片、编辑等业务入口判断会员能力 | `MembershipPolicyService` |

核心原则：

- Stripe 是支付事实来源。
- 内部 `payment_records` 是用户订单历史和运营排障事实来源。
- 内部 `subscriptions` 和 `membership_grants` 是会员权益事实来源。
- 前端跳转成功只代表用户回到了系统，不代表支付一定已经履约成功。
- 自动开通会员必须由 webhook 驱动，前端轮询只是展示最终状态。

## 5. Stripe 产品与价格设计

### 5.1 Product 与 Price

首版继续沿用当前 VIP 方案：

| 内部计划 | Stripe 模式 | Stripe Price 类型 | 配置项 | 说明 |
| --- | --- | --- | --- | --- |
| VIP 月度 | `subscription` | recurring monthly | `STRIPE_PRICE_VIP_MONTHLY` | 月付订阅。 |
| VIP 年度 | `subscription` | recurring yearly | `STRIPE_PRICE_VIP_YEARLY` | 年付订阅。 |
| VIP 永久 | `payment` | one-time | `STRIPE_PRICE_VIP_LIFETIME` | 一次性付款后授予内部永久会员。 |

建议在 Stripe Dashboard 中使用清晰的 Product/Price 命名：

| Stripe Product | Stripe Price | Price 类型 | metadata |
| --- | --- | --- | --- |
| `AI Article Creator VIP` | `VIP Monthly` | recurring month | `plan=vip, billing_cycle=monthly` |
| `AI Article Creator VIP` | `VIP Yearly` | recurring year | `plan=vip, billing_cycle=yearly` |
| `AI Article Creator VIP Lifetime` | `VIP Lifetime` | one-time | `plan=vip, billing_cycle=lifetime` |

### 5.2 Checkout Session metadata

创建 Checkout Session 时必须写入：

```json
{
  "user_id": "user_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC202605210001",
  "plan": "vip",
  "billing_cycle": "yearly"
}
```

同时设置：

- `client_reference_id=user_id`
- `customer=cus_xxx`
- `line_items[0].price=price_xxx`
- `line_items[0].quantity=1`
- `mode=subscription` 或 `mode=payment`
- `success_url={BILLING_RETURN_URL}?checkout=success&session_id={CHECKOUT_SESSION_ID}`
- `cancel_url={BILLING_RETURN_URL}?checkout=cancel`

建议使用 Stripe idempotency key：

```text
checkout:{payment_record_id}
```

这样后端创建 Checkout Session 时即使请求超时重试，也不会生成多个 Stripe Checkout Session。

## 6. 数据模型设计

### 6.1 新增 `payment_records`

`payment_records` 是用户可见历史订单和支付排障的核心表。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | string(40) | PK | 内部支付记录 ID，建议前缀 `pay_`。 |
| `order_no` | string(64) | unique, not null | 用户可见订单号。 |
| `user_id` | string(40) | FK, index, not null | 所属用户。 |
| `subscription_id` | string(40) | FK, nullable | 关联内部订阅。 |
| `membership_grant_id` | string(40) | FK, nullable | 永久会员授权记录。 |
| `plan` | string(32) | not null | 当前为 `vip`。 |
| `billing_cycle` | string(32) | not null | `monthly`、`yearly`、`lifetime`。 |
| `mode` | string(32) | not null | `subscription` 或 `payment`。 |
| `status` | string(32) | index, not null | 支付状态。 |
| `fulfillment_status` | string(32) | index, not null | 履约状态。 |
| `stripe_customer_id` | string(255) | index, nullable | Stripe Customer ID。 |
| `stripe_checkout_session_id` | string(255) | unique, nullable | Stripe Checkout Session ID。 |
| `stripe_subscription_id` | string(255) | index, nullable | Stripe Subscription ID。 |
| `stripe_invoice_id` | string(255) | unique, nullable | Stripe Invoice ID。 |
| `stripe_payment_intent_id` | string(255) | unique, nullable | Stripe PaymentIntent ID。 |
| `stripe_charge_id` | string(255) | index, nullable | Stripe Charge ID。 |
| `stripe_price_id` | string(255) | nullable | Stripe Price ID。 |
| `stripe_product_id` | string(255) | nullable | Stripe Product ID。 |
| `amount_subtotal` | integer | nullable | 折扣前金额，最小货币单位。 |
| `amount_discount` | integer | nullable | 折扣金额，最小货币单位。 |
| `amount_tax` | integer | nullable | 税费金额，最小货币单位。 |
| `amount_total` | integer | nullable | 实付金额，最小货币单位。 |
| `currency` | string(10) | nullable | 货币，例如 `usd`。 |
| `period_start` | datetime | nullable | 订阅服务周期开始。 |
| `period_end` | datetime | nullable | 订阅服务周期结束。 |
| `checkout_expires_at` | datetime | nullable | Checkout Session 过期时间。 |
| `paid_at` | datetime | nullable | 支付成功时间。 |
| `failed_at` | datetime | nullable | 失败时间。 |
| `canceled_at` | datetime | nullable | 取消时间。 |
| `refunded_at` | datetime | nullable | 退款时间。 |
| `hosted_invoice_url` | string(1000) | nullable | Stripe 发票页面。 |
| `invoice_pdf` | string(1000) | nullable | Stripe PDF 发票。 |
| `latest_stripe_event_id` | string(255) | nullable | 最近处理的 Stripe event。 |
| `failure_code` | string(120) | nullable | 失败代码。 |
| `failure_message` | string(1000) | nullable | 失败说明。 |
| `metadata_json` | JSON | not null | Stripe 摘要、调试上下文和扩展字段。 |
| `created_at` | datetime | not null | 创建时间。 |
| `updated_at` | datetime | not null | 更新时间。 |

推荐索引：

- `ix_payment_records_user_id_created_at`
- `ix_payment_records_status`
- `ix_payment_records_fulfillment_status`
- `ix_payment_records_stripe_customer_id`
- `ix_payment_records_stripe_subscription_id`
- `uq_payment_records_order_no`
- `uq_payment_records_stripe_checkout_session_id`
- `uq_payment_records_stripe_invoice_id`
- `uq_payment_records_stripe_payment_intent_id`

### 6.2 支付状态枚举

建议新增 `PaymentRecordStatus`：

| 状态 | 说明 |
| --- | --- |
| `created` | 内部支付记录已创建，但尚未创建 Stripe Checkout Session。 |
| `open` | Checkout Session 已创建，等待用户完成支付。 |
| `paid` | Stripe 已确认支付成功。 |
| `active` | 订阅有效或会员权益已经生效。 |
| `past_due` | 订阅付款异常。 |
| `failed` | 支付失败。 |
| `canceled` | 用户取消 Checkout 或订阅已取消。 |
| `expired` | Checkout Session 过期或订阅已结束。 |
| `refunded` | 已退款。 |
| `disputed` | 发生争议。 |

建议新增 `PaymentFulfillmentStatus`：

| 状态 | 说明 |
| --- | --- |
| `pending` | 等待 webhook 履约。 |
| `fulfilled` | 已完成会员开通或周期刷新。 |
| `failed` | 履约失败，需要重试或人工处理。 |
| `reverted` | 已因退款、争议或撤销回滚权益。 |
| `ignored` | 不需要履约，例如重复事件或无关事件。 |

### 6.3 对现有表的增强

`subscriptions` 建议补强：

- webhook 更新订阅时同步 `stripe_price_id` 和 `stripe_product_id`。
- `stripe_checkout_session_id` 只保存首次或最近一次 checkout session，不作为唯一订单历史。
- `current_period_start` 和 `current_period_end` 应以 Stripe subscription 或 invoice 的周期为准。

`membership_grants` 建议补强：

- 对 `source` + `source_id` 增加唯一约束，防止永久会员重复授权。
- 永久会员 `source=stripe_payment`，`source_id` 优先使用 `payment_intent`，缺失时使用 `checkout_session_id`。

`stripe_events` 建议补强：

- 保留当前 `id` 作为 Stripe event id 主键。
- 增加可选字段 `processing_started_at`、`processed_at`、`retry_count`、`last_error_at`。
- 管理后台失败列表继续读取 `processed=false AND error_message IS NOT NULL`。

## 7. 后端服务设计

### 7.1 BillingService 职责

`BillingService` 继续作为支付领域服务，但需要拆分清晰的内部方法：

- `list_plans()`：返回可购买计划。
- `create_checkout_session()`：创建内部支付记录和 Stripe Checkout Session。
- `get_checkout_session_status()`：返回 checkout session 对应的内部状态。
- `list_payment_records()`：返回当前用户历史订单。
- `get_payment_record()`：返回当前用户单个订单详情。
- `create_customer_portal_session()`：创建 Customer Portal。
- `handle_webhook()`：签名验证、事件落库、事件分发。
- `_fulfill_checkout_session()`：处理首次购买成功。
- `_sync_subscription()`：同步订阅状态。
- `_sync_invoice_payment()`：同步发票支付和续费记录。
- `_handle_payment_failure()`：处理付款失败。
- `_handle_refund_or_dispute()`：处理退款和争议。

### 7.2 Checkout 创建流程

接口：

```http
POST /api/billing/checkout-sessions
```

流程：

1. 校验用户登录、账号状态和 CSRF。
2. 校验 `plan=vip` 和 `billing_cycle`。
3. 根据 `billing_cycle` 选择 Stripe price。
4. 查找或创建 Stripe Customer。
5. 创建内部 `payment_records`：
   - `status=created`
   - `fulfillment_status=pending`
   - `mode=subscription/payment`
   - 写入用户、计划、周期、price 和金额配置。
6. 调用 Stripe `checkout.sessions.create`：
   - 设置 `customer`。
   - 设置 `client_reference_id`。
   - 设置 `metadata`。
   - 设置 `success_url` 和 `cancel_url`。
   - 设置 `line_items`。
   - 使用 idempotency key。
7. 回写 `stripe_checkout_session_id`、`checkout_expires_at`、`status=open`。
8. 返回 `checkout_url`、`session_id`、`payment_record_id` 和 `order_no`。

成功响应建议：

```json
{
  "checkout_url": "https://checkout.stripe.com/...",
  "session_id": "cs_test_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC202605210001"
}
```

### 7.3 Checkout 状态查询

接口：

```http
GET /api/billing/checkout-sessions/{session_id}/status
```

权限：

- 登录用户。
- 只能查询自己的支付记录。

成功响应：

```json
{
  "session_id": "cs_test_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC202605210001",
  "status": "active",
  "fulfillment_status": "fulfilled",
  "membership": {
    "tier": "vip",
    "billing_cycle": "yearly",
    "status": "active"
  }
}
```

用途：

- 支付成功返回页轮询展示。
- webhook 延迟时提示用户“支付确认中”。
- 失败时展示明确错误和账单门户入口。

### 7.4 支付记录查询

接口：

```http
GET /api/billing/payment-records?limit=20&cursor=...
```

权限：

- 登录用户。
- 只返回当前用户的支付记录。

成功响应：

```json
{
  "items": [
    {
      "id": "pay_123",
      "order_no": "AIAC202605210001",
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

详情接口：

```http
GET /api/billing/payment-records/{payment_record_id}
```

详情中可以额外返回：

- 失败原因。
- 最近 Stripe event id。
- Checkout Session id。
- 订阅 id。
- Customer Portal 是否可打开。

## 8. Webhook 设计

### 8.1 通用处理流程

接口：

```http
POST /api/billing/stripe/webhook
```

流程：

1. 读取原始 request body。
2. 读取 `Stripe-Signature` header。
3. 使用 `STRIPE_WEBHOOK_SECRET` 和 `client.construct_event()` 验证签名。
4. 获取 `event.id` 和 `event.type`。
5. 查询 `stripe_events`：
   - 已存在且 `processed=true`：直接返回成功。
   - 不存在：写入 event payload。
   - 已存在但未处理成功：允许重试处理。
6. 按事件类型分发到业务处理器。
7. 业务处理与 `stripe_events.processed=true` 在同一事务中提交。
8. 处理失败时写入 `error_message`，返回非 2xx，由 Stripe 后续重试。

### 8.2 事件处理矩阵

| Stripe event | 支付记录行为 | 会员行为 |
| --- | --- | --- |
| `checkout.session.completed` | 按 `checkout_session_id` 找到支付记录，标记支付完成或待订阅确认 | subscription 模式绑定订阅；payment+lifetime 模式授予永久 VIP |
| `checkout.session.async_payment_succeeded` | 标记支付成功 | 执行和 `checkout.session.completed` 同等履约 |
| `checkout.session.async_payment_failed` | 标记支付失败 | 不开通会员 |
| `checkout.session.expired` | 标记 Checkout 过期 | 不开通会员 |
| `customer.subscription.created` | 关联订阅支付记录 | 创建或更新 `subscriptions` |
| `customer.subscription.updated` | 更新周期、状态和 price | 同步 `active/past_due/cancelled/expired` |
| `customer.subscription.deleted` | 标记订阅取消或过期 | 取消订阅型 VIP，若仍有永久授权则会员仍为 VIP |
| `invoice.paid` | 创建或更新发票支付记录，保存发票链接 | 标记订阅 active，刷新周期 |
| `invoice.payment_failed` | 创建或更新失败记录 | 标记订阅 past_due，提示用户更新支付方式 |
| `refund.created` | 标记退款 | 永久会员自动撤销或进入人工复核 |
| `charge.refunded` | 标记退款 | 同上 |
| `charge.dispute.created` | 标记争议 | 冻结或人工复核高风险权益 |
| `entitlements.active_entitlement_summary.updated` | 不一定生成支付记录 | 同步 `user_entitlements` |

### 8.3 业务幂等策略

Webhook 幂等分为两层。

第一层：事件幂等。

- `stripe_events.id` 是 Stripe event id。
- 同一个 event id 只处理一次。
- 重复事件返回 200，`duplicate=true`。

第二层：业务幂等。

- 同一个 `stripe_checkout_session_id` 只能绑定一条支付记录。
- 同一个 `stripe_invoice_id` 只能生成或更新一条支付记录。
- 同一个 `stripe_payment_intent_id` 只能生成或更新一条支付记录。
- 同一个永久会员授权的 `source + source_id` 只能生成一个 `membership_grants`。
- 同一 webhook 即使被不同事件类型重复触发，也不能重复开通永久会员、重复刷新会员或重复写订单。

### 8.4 自动开通会员规则

订阅会员：

1. `checkout.session.completed` 到达后，根据 metadata 找到用户和支付记录。
2. 写入或更新 `subscriptions`：
   - `plan=vip`
   - `billing_cycle=monthly/yearly`
   - `source=stripe_subscription`
   - `stripe_customer_id`
   - `stripe_subscription_id`
   - `status=active` 或根据 Stripe status 映射。
3. `invoice.paid` 到达后，更新当前周期、发票链接和支付记录。
4. 会员快照由 `MembershipPolicyService` 读取最新订阅状态。

永久会员：

1. `checkout.session.completed` 到达后确认 `mode=payment` 且 `billing_cycle=lifetime`。
2. 根据 `payment_intent` 或 `checkout_session_id` 创建 `membership_grants`。
3. 写入或更新 `subscriptions` 快照：
   - `plan=vip`
   - `billing_cycle=lifetime`
   - `source=stripe_payment`
   - `status=active`
   - `lifetime_granted_at=now`
4. 支付记录标记 `status=active`、`fulfillment_status=fulfilled`。

退款和争议：

- 对订阅型会员，订阅状态以 Stripe subscription 后续事件为准。
- 对永久会员，收到退款或争议事件后：
  - 首版建议自动撤销 `source=stripe_payment` 的 `membership_grants`。
  - 同时将支付记录标记为 `refunded` 或 `disputed`。
  - 写入 `revoked_reason=refund.created/charge.dispute.created`。
  - 如果用户还有其他有效订阅或授权，会员快照仍可能保持 VIP。

## 9. 前端设计

### 9.1 VIP 页面

现有 `/billing` 页面继续作为会员中心，但需要增强：

- 展示当前会员状态：
  - 免费用户。
  - VIP 月度会员。
  - VIP 年度会员。
  - VIP 永久会员。
  - 管理员无限制。
- 展示支付状态反馈：
  - `checkout=success`：显示“支付确认中”，轮询状态。
  - `checkout=cancel`：显示“已取消支付”。
  - `past_due`：显示“付款异常，请更新支付方式”。
  - `fulfilled`：显示“VIP 已开通”。
- 价格卡片从后端 `GET /api/billing/plans` 获取，避免前端硬编码价格。
- 购买按钮调用 `POST /api/billing/checkout-sessions`。
- 账单门户按钮调用 `POST /api/billing/customer-portal-sessions`。

### 9.2 历史订单页面

新增路由建议：

```text
/billing/orders
```

也可以作为 `/billing` 页面的 tab：

- `会员方案`
- `历史订单`

历史订单表格字段：

| 列 | 说明 |
| --- | --- |
| 订单号 | `order_no` |
| 会员计划 | VIP 月度、VIP 年度、VIP 永久 |
| 金额 | 根据 `amount_total` 和 `currency` 格式化 |
| 状态 | 支付中、已支付、已开通、付款失败、已取消、已退款、争议处理中 |
| 服务周期 | `period_start` 到 `period_end`，永久会员展示“永久” |
| 支付时间 | `paid_at` |
| 操作 | 查看详情、查看发票、打开账单门户 |

订单详情弹窗或详情页展示：

- 订单号。
- Stripe Checkout Session ID。
- Stripe Invoice ID。
- 支付金额。
- 支付状态。
- 履约状态。
- 失败原因。
- 发票链接。
- 账单门户入口。

### 9.3 支付返回状态轮询

用户从 Stripe 返回：

```text
/billing?checkout=success&session_id=cs_test_123
```

前端流程：

1. 读取 `session_id`。
2. 调用 `GET /api/billing/checkout-sessions/{session_id}/status`。
3. 若 `fulfillment_status=fulfilled`：
   - 刷新 `auth.membership`。
   - 展示 VIP 已开通。
4. 若 `status=open/paid` 且未 fulfilled：
   - 每 2 秒轮询一次，最多 30 秒。
   - 超时后提示“支付已提交，会员开通可能稍有延迟，请稍后刷新或查看订单”。
5. 若 `failed/canceled/expired`：
   - 展示失败或取消原因。
   - 提供重新购买按钮。

## 10. 接口设计汇总

### 10.1 获取会员计划

```http
GET /api/billing/plans
```

权限：

- 登录用户。

响应：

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

### 10.2 创建 Checkout Session

```http
POST /api/billing/checkout-sessions
```

权限：

- 登录用户。
- 需要 CSRF。

请求：

```json
{
  "plan": "vip",
  "billing_cycle": "yearly"
}
```

响应：

```json
{
  "checkout_url": "https://checkout.stripe.com/...",
  "session_id": "cs_test_123",
  "payment_record_id": "pay_123",
  "order_no": "AIAC202605210001"
}
```

### 10.3 查询 Checkout 状态

```http
GET /api/billing/checkout-sessions/{session_id}/status
```

权限：

- 登录用户。
- 只能查询自己的支付记录。

### 10.4 查询支付记录

```http
GET /api/billing/payment-records
GET /api/billing/payment-records/{payment_record_id}
```

权限：

- 登录用户。
- 只能查询自己的支付记录。

### 10.5 创建 Customer Portal Session

```http
POST /api/billing/customer-portal-sessions
```

权限：

- 登录用户。
- 需要 CSRF。

说明：

- 用户已有 Stripe customer 才能打开。
- 没有 Stripe customer 时返回 `409 stripe_customer_missing`。

### 10.6 Stripe Webhook

```http
POST /api/billing/stripe/webhook
```

权限：

- 不使用用户 session。
- 不需要 CSRF。
- 必须验证 `Stripe-Signature`。

## 11. TypeScript 类型建议

```ts
export type PaymentRecordStatus =
  | 'created'
  | 'open'
  | 'paid'
  | 'active'
  | 'past_due'
  | 'failed'
  | 'canceled'
  | 'expired'
  | 'refunded'
  | 'disputed'

export type PaymentFulfillmentStatus =
  | 'pending'
  | 'fulfilled'
  | 'failed'
  | 'reverted'
  | 'ignored'

export interface BillingPlan {
  plan: 'vip'
  billing_cycle: 'monthly' | 'yearly' | 'lifetime'
  name: string
  amount: number
  currency: string
  mode: 'subscription' | 'payment'
  features: string[]
}

export interface CheckoutSessionResponse {
  checkout_url: string
  session_id: string
  payment_record_id: string
  order_no: string
}

export interface CheckoutSessionStatus {
  session_id: string
  payment_record_id: string
  order_no: string
  status: PaymentRecordStatus
  fulfillment_status: PaymentFulfillmentStatus
  membership?: MembershipSnapshot | null
}

export interface PaymentRecordRead {
  id: string
  order_no: string
  plan: 'vip'
  billing_cycle: 'monthly' | 'yearly' | 'lifetime'
  mode: 'subscription' | 'payment'
  status: PaymentRecordStatus
  fulfillment_status: PaymentFulfillmentStatus
  amount_total?: number | null
  currency?: string | null
  period_start?: string | null
  period_end?: string | null
  paid_at?: string | null
  hosted_invoice_url?: string | null
  invoice_pdf?: string | null
}
```

## 12. 权限、安全与合规边界

### 12.1 支付安全

- 前端不接触银行卡号和支付敏感信息。
- 所有支付表单由 Stripe Checkout 托管。
- Stripe secret key 只存在后端环境变量。
- webhook secret 只存在后端环境变量。
- webhook 必须使用原始 body 验签，不能先解析 JSON 再验签。

### 12.2 访问控制

- `POST /api/billing/checkout-sessions` 必须登录且需要 CSRF。
- `POST /api/billing/customer-portal-sessions` 必须登录且需要 CSRF。
- `GET /api/billing/payment-records` 只能返回当前用户数据。
- `GET /api/billing/payment-records/{id}` 必须校验 `payment_record.user_id == current_user.id`。
- 管理员支付排障接口后续如新增，应放在 `/api/admin/billing/*`，并写审计日志。

### 12.3 状态信任边界

- 前端 query 参数 `checkout=success` 不可信。
- 前端传入的 `session_id` 只用于查询，不用于开通会员。
- 会员开通只能由 webhook fulfillment 或管理员授权触发。
- 订阅状态以 Stripe webhook 同步后的内部快照为准。
- 业务使用会员能力时只读取 `MembershipPolicyService`，不直接信任前端展示状态。

### 12.4 数据保留

- `payment_records` 保存用户订单历史，默认长期保留。
- `stripe_events.payload_json` 保存 webhook payload，建议只保存必要字段或在后续引入脱敏策略。
- 不保存完整银行卡信息、CVC、支付方式敏感详情。
- 发票链接来自 Stripe，可展示给订单所属用户。

## 13. 错误码设计

建议新增或补充以下错误码：

| HTTP | code | 场景 |
| --- | --- | --- |
| 400 | `invalid_billing_cycle` | 不支持的 VIP 周期。 |
| 400 | `checkout_session_invalid` | Checkout session id 非法或无法识别。 |
| 401 | `unauthenticated` | 未登录。 |
| 403 | `csrf_failed` | CSRF 校验失败。 |
| 403 | `payment_record_forbidden` | 访问了不属于自己的支付记录。 |
| 404 | `payment_record_not_found` | 支付记录不存在。 |
| 409 | `stripe_customer_missing` | 用户没有 Stripe customer，无法打开 Portal。 |
| 409 | `checkout_session_not_open` | 试图复用或跳转已关闭的 Checkout Session。 |
| 503 | `stripe_not_configured` | Stripe key、price 或 webhook secret 未配置。 |
| 503 | `stripe_api_error` | Stripe API 调用失败。 |

## 14. 配置项

已有配置继续保留：

```env
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_PRICE_VIP_MONTHLY=
STRIPE_PRICE_VIP_YEARLY=
STRIPE_PRICE_VIP_LIFETIME=
BILLING_RETURN_URL=http://localhost:5173/billing
STRIPE_SUCCESS_URL=
STRIPE_CANCEL_URL=
STRIPE_CUSTOMER_PORTAL_RETURN_URL=
```

建议新增：

```env
BILLING_ORDER_NO_PREFIX=AIAC
BILLING_CHECKOUT_REUSE_MINUTES=30
BILLING_SUCCESS_POLL_MAX_SECONDS=30
```

说明：

- `BILLING_ORDER_NO_PREFIX` 用于生成用户可见订单号。
- `BILLING_CHECKOUT_REUSE_MINUTES` 用于控制是否复用同一用户同一计划下未过期的 open checkout。
- `BILLING_SUCCESS_POLL_MAX_SECONDS` 用于前端默认轮询时长，可由后端计划接口下发。

## 15. 迁移与兼容策略

### 15.1 现有数据兼容

当前系统可能已经存在：

- `subscriptions.stripe_checkout_session_id`
- `subscriptions.stripe_customer_id`
- `subscriptions.stripe_subscription_id`
- `membership_grants.source=stripe_payment`
- `stripe_events`

新增 `payment_records` 后：

- 不强制回填历史测试数据。
- 如已有真实订阅数据，可提供一次性管理脚本按 `subscriptions` 回填粗粒度支付记录。
- 后续所有新 Checkout 和 webhook 发票事件都必须写入 `payment_records`。

### 15.2 接口兼容

`POST /api/billing/checkout-sessions` 继续兼容现有响应字段：

- `checkout_url`
- `session_id`

同时新增：

- `payment_record_id`
- `order_no`

前端旧逻辑仍可通过 `checkout_url` 跳转，新逻辑可使用新增字段做状态反馈。

## 16. 实施计划

### 16.1 第一批：支付记录模型与接口

目标：

- 新增 `PaymentRecord` 模型。
- 新增 Alembic 迁移。
- 新增 schema 和枚举。
- 新增用户支付记录列表和详情接口。
- 更新接口文档。

验收：

- 用户只能看到自己的订单。
- 管理员或其他用户不能通过 IDOR 读取他人支付记录。
- 单元测试覆盖列表、详情和权限边界。

### 16.2 第二批：Checkout 改造

目标：

- 创建 Checkout 前写入 `payment_records`。
- Checkout metadata 写入 `payment_record_id` 和 `order_no`。
- Stripe 请求使用 idempotency key。
- 返回 `payment_record_id` 和 `order_no`。
- 增加 checkout status 查询接口。

验收：

- 月度、年度、永久三个周期都能创建支付记录。
- Stripe 未配置时返回 `stripe_not_configured`。
- Checkout Session 与内部支付记录一一绑定。

### 16.3 第三批：Webhook 履约增强

目标：

- `checkout.session.completed` 同步支付记录并自动开通会员。
- `invoice.paid` 生成续费记录并刷新订阅周期。
- `invoice.payment_failed` 标记付款异常。
- `refund.created`、`charge.refunded`、`charge.dispute.created` 同步退款和争议。
- 业务层唯一键防止重复履约。

验收：

- 同一个 webhook 重复发送不会重复开通永久会员。
- 同一个 invoice 重复发送不会重复生成订单。
- 支付成功后会员快照变为 VIP。
- 支付失败后会员状态标记为 `past_due`。

### 16.4 第四批：前端 VIP 和订单页面

目标：

- `/billing` 展示支付返回状态。
- `/billing` 购买卡片从后端计划接口读取。
- 新增 `/billing/orders` 或订单 tab。
- 支持查看发票和打开账单门户。

验收：

- 成功返回后展示“支付确认中”并自动刷新为 VIP。
- 取消返回后展示取消状态。
- 历史订单能展示金额、周期、状态和发票入口。

### 16.5 第五批：真实 Stripe 测试闭环

目标：

- 使用 Stripe test mode 完成真实 Checkout。
- 使用 Stripe CLI 本地转发 webhook。
- 使用测试卡验证支付成功、支付失败和订阅续费事件。

建议命令：

```bash
stripe listen --forward-to localhost:8000/api/billing/stripe/webhook
stripe trigger checkout.session.completed
stripe trigger invoice.paid
stripe trigger invoice.payment_failed
```

真实 Checkout 需要配置：

- `STRIPE_SECRET_KEY`
- `STRIPE_WEBHOOK_SECRET`
- `STRIPE_PRICE_VIP_MONTHLY`
- `STRIPE_PRICE_VIP_YEARLY`
- `STRIPE_PRICE_VIP_LIFETIME`

## 17. 测试计划

### 17.1 后端测试

应补充：

- `PaymentRecord` 模型迁移测试。
- 创建 Checkout 时写入支付记录。
- Checkout Session metadata 正确。
- Stripe idempotency key 正确。
- checkout status 只能查询自己的 session。
- 支付记录列表只返回当前用户记录。
- webhook 签名缺失和签名错误。
- webhook event id 重复投递。
- `checkout.session.completed` 自动开通订阅 VIP。
- lifetime 支付自动创建 `membership_grants`。
- `invoice.paid` 创建或更新续费支付记录。
- `invoice.payment_failed` 标记 `past_due`。
- refund/dispute 撤销永久会员授权。

### 17.2 前端测试

应补充：

- `billing API client` 覆盖计划列表、支付记录列表和 checkout status。
- `/billing` 渲染免费、VIP、past_due 和管理员状态。
- 支付成功 query 参数触发轮询。
- 支付取消 query 参数展示取消提示。
- 订单页面展示空状态、加载态、失败态和订单表格。
- 发票链接和账单门户按钮状态正确。

### 17.3 浏览器验收

应覆盖：

- 免费用户进入会员中心并发起月度购买。
- Checkout 创建成功后前端跳转到 Stripe URL。
- 模拟 webhook 后返回会员中心展示 VIP 已开通。
- 用户查看历史订单看到刚才订单。
- 付款失败状态展示账单门户入口。
- 管理员或其他用户不能访问该用户订单。

## 18. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| Webhook 延迟 | 用户付款后短时间看不到 VIP | 前端展示“支付确认中”，轮询状态，订单页保留 pending 状态。 |
| Webhook 重复投递 | 重复开通会员或重复写订单 | `stripe_events` + 业务唯一键双层幂等。 |
| Webhook 乱序 | 先收到 invoice 后收到 checkout | 处理器按 Stripe ID upsert，必要时通过 customer/subscription 反查用户。 |
| 用户关闭 Checkout | 内部订单停留 open | 通过 `checkout.session.expired` 或定期任务标记 expired。 |
| 永久会员退款 | 已退款但权益仍有效 | refund/dispute 事件撤销 `membership_grants`，保留人工复核入口。 |
| Stripe 配置缺失 | 用户无法支付 | 创建 Checkout 前集中检查配置并返回 `stripe_not_configured`。 |
| 前端状态被篡改 | 越权获得 VIP | 前端状态不参与会员开通，服务端 webhook 和 `MembershipPolicyService` 为准。 |
| 发票链接泄露 | 用户订单信息暴露 | 支付记录接口强制校验 `user_id`，前端只展示当前用户订单。 |

## 19. 完成定义

本支付集成功能进入 `Ready for Human QA` 需要满足：

- `payment_records` 模型、迁移和枚举已实现。
- Checkout 创建、状态查询、支付记录查询接口已实现。
- Webhook 自动开通会员、续费、失败、退款和争议处理已实现。
- 前端 VIP 页面和历史订单页面已实现。
- 接口文档已同步更新到 `docs/api/`。
- 状态文档已同步更新到 `docs/status/`。
- 后端测试、前端测试、构建和迁移演练通过。
- 至少使用 Stripe test mode 或 mock webhook 完成核心闭环验证。
- 最终回复明确说明验证命令和结果。
- 未经用户明确要求，不执行 `git commit`、`git push`、创建 PR 或部署。

## 20. 后续迭代

后续可以独立设计：

- 管理员支付记录后台。
- 订单导出和财务对账。
- 优惠券和促销码。
- 多币种和地区化价格。
- 企业团队账单和席位计费。
- 额度包和按量购买。
- 更细粒度的 Stripe Entitlements 同步策略。
