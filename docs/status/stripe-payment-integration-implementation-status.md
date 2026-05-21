# Stripe 支付集成实现状态

## 文档状态

- 状态：Ready for Human QA
- 创建日期：2026-05-21
- 对应设计文档：`docs/design/stripe-payment-integration-design.md`
- 对应接口文档：`docs/api/vip-membership-api.md`

## 1. 已完成范围

本批次根据 Stripe 支付集成设计方案实现以下能力：

- 新增用户可见支付记录模型 `payment_records`。
- 新增支付状态和履约状态枚举。
- 新增 Stripe 支付记录 Alembic 迁移。
- Checkout 创建前写入内部支付记录。
- Checkout Session metadata 写入 `user_id`、`payment_record_id`、`order_no`、`plan`、`billing_cycle`。
- Checkout Session 创建使用 `checkout:{payment_record_id}` 作为 Stripe idempotency key。
- Checkout 响应新增 `payment_record_id` 和 `order_no`。
- 新增 `GET /api/billing/plans`。
- 新增 `GET /api/billing/checkout-sessions/{session_id}/status`。
- 新增 `GET /api/billing/payment-records`。
- 新增 `GET /api/billing/payment-records/{payment_record_id}`。
- Webhook 履约增强：
  - `checkout.session.completed`
  - `checkout.session.async_payment_succeeded`
  - `checkout.session.async_payment_failed`
  - `checkout.session.expired`
  - `invoice.paid`
  - `invoice.payment_failed`
  - `refund.created`
  - `charge.refunded`
  - `charge.dispute.created`
- 永久会员通过 `membership_grants(source, source_id)` 业务唯一键避免重复授权。
- 付款失败后会员快照保留 `past_due` 状态，同时权益回退到免费能力。
- 前端会员中心改为从后端读取 VIP 计划。
- 前端会员中心支持 Checkout 返回后的状态反馈和轮询。
- 新增历史订单页面 `/billing/orders`。
- 历史订单页面支持查看订单状态、金额、服务周期、发票入口和账单门户入口。

## 2. 涉及文件

后端：

- `backend/app/models/enums.py`
- `backend/app/models/billing.py`
- `backend/app/models/__init__.py`
- `backend/app/core/config.py`
- `backend/app/schemas/billing.py`
- `backend/app/services/billing.py`
- `backend/app/services/membership.py`
- `backend/app/api/routes/billing.py`
- `backend/migrations/versions/20260521_0005_payment_records.py`
- `backend/tests/test_stripe_payment_records.py`

前端：

- `frontend/src/types/auth.ts`
- `frontend/src/api/billing.ts`
- `frontend/src/api/billing.test.ts`
- `frontend/src/router/index.ts`
- `frontend/src/router/routes.test.ts`
- `frontend/src/layouts/AppShell.vue`
- `frontend/src/views/BillingView.vue`
- `frontend/src/views/BillingOrdersView.vue`
- `frontend/src/style.css`

文档：

- `docs/design/stripe-payment-integration-design.md`
- `docs/api/vip-membership-api.md`
- `docs/status/stripe-payment-integration-implementation-status.md`

## 3. 权限和业务约束

- 支付敏感信息不进入前端或本地数据库，仍由 Stripe Checkout 托管。
- Stripe webhook 不使用用户 session，不需要 CSRF，但必须使用 `Stripe-Signature` 和 `STRIPE_WEBHOOK_SECRET` 验签。
- 普通用户只能查询自己的支付记录和 Checkout 状态。
- 前端 `checkout=success` query 参数不具备开通会员能力，只触发状态查询和展示。
- 会员开通、续费、付款失败、退款和争议以 webhook 同步后的内部状态为准。
- 业务使用会员权益时仍通过 `MembershipPolicyService` 判断。

## 4. 已执行验证

截至本文档更新时已执行：

- 后端全量测试：`backend/.venv/bin/python -m pytest`
  - 结果：64 passed。
- 后端 lint：`backend/.venv/bin/ruff check app tests`
  - 结果：All checks passed。
- 前端全量单元测试：`npm run test:unit`
  - 结果：7 files passed，18 tests passed。
- 前端构建：`npm run build`
  - 结果：通过。
- Alembic 迁移演练：
  - 命令：`DATABASE_URL=sqlite+aiosqlite:////private/tmp/aiac-stripe-payment-browser-3.sqlite .venv/bin/alembic upgrade head`
  - 结果：通过，已执行到 `20260521_0005`。
- 浏览器端到端验收：
  - 命令：`node output/playwright/stripe-payment/e2e.mjs`
  - 结果：通过。
  - 覆盖：注册用户、签名 webhook 模拟 `checkout.session.completed`、签名 webhook 模拟 `invoice.paid`、会员中心支付成功状态、历史订单列表、失败订单状态、订单详情面板。
  - 截图：
    - `output/playwright/stripe-payment/01-billing-success-status.png`
    - `output/playwright/stripe-payment/02-payment-records.png`
    - `output/playwright/stripe-payment/03-payment-record-detail.png`

本轮真实 Stripe test mode 支付补充验证：

- 修复并验证刷新 session 后的 CSRF 恢复：
  - 根因：`GET /api/auth/session` 已登录响应返回空 `csrf_token`，页面刷新后会员中心创建 Checkout Session 会因为缺少 `X-CSRF-Token` 被拒绝。
  - 修复：会话恢复时校验 CSRF cookie；缺失或不匹配时轮换新的 CSRF token 并重新设置 `aiac_csrf`。
  - 验证：`backend/.venv/bin/python -m pytest tests/test_auth_users.py -q`，结果 `7 passed`。
- 修复并验证当前 `stripe-python` SDK 调用方式：
  - 根因：`stripe.StripeClient(...).v1.*.create(...)` 在当前 SDK 中需要 `params={...}`，Checkout 幂等键需要通过 `options={"idempotency_key": ...}` 传入。
  - 修复范围：Stripe Customer、Checkout Session、Customer Portal 创建调用。
  - 验证：`backend/.venv/bin/python -m pytest tests/test_stripe_payment_records.py::test_checkout_creates_payment_record_and_status_for_current_user tests/test_vip_membership.py::test_checkout_and_portal_sessions_use_configured_billing_cycles -q`，结果 `2 passed`。
- 真实浏览器支付验证：
  - 月度 VIP：使用 Stripe test card `4242424242424242`、CVC `123` 完成 Checkout，回跳会员中心后显示 `VIP 已开通` 和 `VIP 月度会员`，历史订单显示月度订单已开通。
  - 年度 VIP：使用同一测试卡完成 Checkout，回跳会员中心后显示 `VIP 已开通` 和 `VIP 年度会员`，历史订单显示年度订单已开通。
  - 永久 VIP：使用同一测试卡完成 Checkout，回跳会员中心后显示 `VIP 永久会员`，历史订单显示永久订单和永久服务周期。
  - Stripe webhook：三种支付期间本地 `stripe listen --forward-to http://127.0.0.1:8001/api/billing/stripe/webhook` 均收到 webhook，后端响应均为 `200 OK`。
  - Customer Portal：月度支付后从历史订单页打开账单门户，成功跳转到 `billing.stripe.com`。
- 数据库回查：
  - `payment_records` 中月度、年度、永久会员订单均为 `status=active`、`fulfillment_status=fulfilled`。
  - `subscriptions` 中月度、年度为 `source=stripe_subscription`，永久会员为 `source=stripe_payment` 且写入 `lifetime_granted_at`。
- 本轮截图目录：
  - `output/playwright/stripe-payment-e2e/07-monthly-success.png`
  - `output/playwright/stripe-payment-e2e/08-monthly-orders.png`
  - `output/playwright/stripe-payment-e2e/yearly-03-success.png`
  - `output/playwright/stripe-payment-e2e/yearly-04-orders.png`
  - `output/playwright/stripe-payment-e2e/lifetime-03-success.png`
  - `output/playwright/stripe-payment-e2e/lifetime-04-orders.png`

## 5. 已知限制

- 当前 VIP 计划金额在后端接口中按首版默认金额返回：月度 19 美元、年度 190 美元、永久 399 美元。
- 当前 `GET /api/billing/payment-records` 已返回 `next_cursor=null`，后续订单量增长后可补游标分页。
- 本地真实支付闭环依赖正在运行的 Stripe CLI webhook 转发；更换开发机器或重启 `stripe listen` 后需要同步新的 `STRIPE_WEBHOOK_SECRET` 并重启后端。
