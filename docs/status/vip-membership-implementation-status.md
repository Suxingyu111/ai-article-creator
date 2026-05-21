# VIP 会员体系实现状态

## 文档状态

- 状态：Ready for Human QA
- 创建日期：2026-05-21
- 对应设计文档：`docs/design/vip-membership-design.md`
- 对应接口文档：`docs/api/vip-membership-api.md`

## 1. 已完成范围

本批次已根据 VIP 会员体系设计完成首版全链路实现：

- 免费用户、VIP 用户、管理员三类会员上下文。
- 免费用户文章生成次数限制。
- VIP 用户文章生成不限次数。
- 管理员文章生成和图片 provider 权限豁免。
- 免费用户图片来源限制。
- VIP 用户全部图片来源开放。
- 月度、年度、永久会员 Checkout Session 创建。
- Stripe Customer Portal Session 创建。
- Stripe webhook 签名校验、幂等保存和核心事件处理。
- 永久会员内部授权 `membership_grants`。
- 管理员授予和撤销内部会员授权。
- VIP 和管理员用量记录 `membership_usage_events`。
- 非管理员创作任务并发保护。
- 会员级配图槽位上限。
- AI 编辑助手接入会员策略。
- 素材调整接入 provider 和 AI 生图会员策略。
- 后台会员用量统计。
- 后台 Stripe webhook 失败事件入口。
- 前端会员中心、额度面板、新建页 provider 禁用和管理员会员操作。
- 前端编辑器对 AI 编辑助手展示 VIP 权益状态。
- 设计文档状态从 `Review` 更新为 `Approved`。

## 2. 后端实现

### 2.1 模型和迁移

新增或增强：

- `subscriptions` 增强字段：
  - `billing_cycle`
  - `source`
  - `stripe_price_id`
  - `stripe_product_id`
  - `stripe_checkout_session_id`
  - `cancel_at_period_end`
  - `ended_at`
  - `lifetime_granted_at`
  - `admin_note`
- `membership_grants`：
  - 保存永久会员、管理员赠送、迁移补偿等内部授权。
- `membership_usage_events`：
  - 保存 VIP 和管理员不扣额度场景下的真实使用记录。

新增迁移：

- `backend/migrations/versions/20260521_0004_vip_membership.py`

### 2.2 服务模块

新增：

- `backend/app/services/membership.py`
  - `MembershipPolicyService`
  - `MembershipContext`
  - `serialize_grant`
  - 免费/VIP/管理员 provider 权限判断。
  - VIP 和管理员不扣额度、只记录 usage。
  - 通用 entitlement 校验。
  - 会员级配图槽位上限计算。
  - 管理员授予和撤销会员授权。
- `backend/app/services/billing.py`
  - Stripe Checkout Session 创建。
  - Stripe Customer Portal Session 创建。
  - Stripe webhook 解析、签名校验、幂等处理。
  - 永久会员付款后写入内部授权。
  - 订阅状态和 entitlement 同步。

### 2.3 创作流程接入

`ArticleRunService.create_run()` 已改为：

1. 获取当前用户会员快照。
2. 校验请求中的 `visual_preference` 是否允许。
3. 校验非管理员并发任务保护。
4. 写入 `input_json.membership`、`input_json.plan` 和 `input_json.membership_limits`。
5. 免费用户扣减 `article_generation`。
6. VIP 和管理员不扣额度，但写入 `membership_usage_events`。

配图执行上下文已识别 `vip / pro / premium` 为高级链路，VIP 任务会补齐完整 provider entitlement。
配图方案确认和执行阶段会使用任务创建时保存的会员槽位上限，避免执行中会员状态变化影响已创建任务。
AI 编辑助手、素材调整和实际 provider 生成也已接入 `MembershipPolicyService`。

### 2.4 接口

新增：

- `GET /api/billing/membership`
- `POST /api/billing/checkout-sessions`
- `POST /api/billing/customer-portal-sessions`
- `POST /api/billing/stripe/webhook`
- `POST /api/admin/users/{user_id}/membership-grants`
- `POST /api/admin/users/{user_id}/membership-grants/{grant_id}/revoke`
- `GET /api/admin/membership-usage`
- `GET /api/admin/stripe/webhook-failures`

变更：

- `GET /api/admin/users` 返回 `membership` 和 `membership_grants`。
- `GET /api/admin/users/{user_id}` 返回 `membership` 和 `membership_grants`。
- `POST /api/articles/runs` 的会员限制从旧 `QuotaService` 分支收敛到 `MembershipPolicyService`。
- `POST /api/articles/{article_id}/assistant-actions` 需要 `ai_edit_assistant` 权益。
- `POST /api/assets/{asset_id}/revise` 按 action 和 provider 校验会员权益。

## 3. 前端实现

### 3.1 API 和 Store

新增：

- `frontend/src/api/billing.ts`
  - `loadMembership`
  - `createCheckoutSession`
  - `createCustomerPortalSession`

更新：

- `frontend/src/types/auth.ts`
  - 新增 `BillingCycle`
  - 新增 `MembershipTier`
  - 新增 `MembershipSnapshot`
  - 新增 `MembershipQuotaSnapshot`
- `frontend/src/stores/auth.ts`
  - 保存 `membership`
  - 登录、注册、刷新 session 后同步会员快照。
  - `planLabel` 支持 `free / vip / admin`。

### 3.2 页面

更新：

- `frontend/src/views/BillingView.vue`
  - 展示当前计划、状态和不限次数。
  - 展示月度、年度、永久 VIP 购买入口。
  - 支持打开 Stripe Customer Portal。
  - 展示当前可用图片来源。
- `frontend/src/components/QuotaPanel.vue`
  - VIP 和管理员展示“不限”。
  - 免费用户继续展示剩余额度。
- `frontend/src/views/NewCreationView.vue`
  - 根据会员快照禁用不可用 provider。
  - 免费用户看到 VIP 升级提示。
- `frontend/src/views/AdminView.vue`
  - 展示用户会员 tier。
  - VIP/管理员文章额度显示“不限”。
  - 支持管理员授予永久 VIP。
  - 支持管理员撤销最近的内部会员授权。
  - 展示 VIP/管理员真实用量汇总。
  - 展示 Stripe webhook 失败事件。
- `frontend/src/components/ArticleEditorPane.vue`
  - AI 编辑助手按钮按会员权益启用。
  - 免费用户看到 VIP 权益状态，后端仍做强制校验。

## 4. 权限和业务约束

- 免费用户默认可用 provider：
  - `svg`
  - `mermaid`
  - `iconify`
  - `openverse`
  - `pexels`
- VIP 默认可用 provider：
  - `pexels`
  - `unsplash`
  - `pixabay`
  - `openverse`
  - `nano_banana`
  - `openai_image`
  - `mermaid`
  - `iconify`
  - `local_meme_template`
  - `imgflip`
  - `giphy`
  - `bing_meme`
  - `svg`
- 管理员不受会员和 provider 权限限制。
- 管理员豁免不跳过账号状态、CSRF、内容安全、provider 配置和系统级稳定性保护。
- Stripe webhook 重复投递不会重复处理。
- 永久会员通过 `membership_grants` 表表达，不伪装成长周期订阅。
- 免费额度初始化读取 `FREE_ARTICLE_GENERATION_LIMIT` 和 `FREE_STOCK_SEARCH_LIMIT`。
- 免费用户默认最多 1 个进行中创作任务，VIP 使用 `VIP_MAX_CONCURRENT_RUNS`。
- 免费任务使用 `MAX_ASSET_SLOTS_PER_ARTICLE`，VIP 和管理员任务使用 `VIP_MAX_ASSET_SLOTS_PER_ARTICLE`。
- AI 编辑助手需要 `ai_edit_assistant`。
- AI 生图和图片编辑需要 `ai_image_generation`；素材 `regenerate` 会按目标 provider 判断，目标为 `svg`、`mermaid`、`iconify` 时不消耗 AI 生图权益。

## 5. 配置项

新增配置：

```env
STRIPE_PRICE_VIP_MONTHLY=
STRIPE_PRICE_VIP_YEARLY=
STRIPE_PRICE_VIP_LIFETIME=
STRIPE_SUCCESS_URL=
STRIPE_CANCEL_URL=
STRIPE_CUSTOMER_PORTAL_RETURN_URL=
FREE_ARTICLE_GENERATION_LIMIT=5
FREE_STOCK_SEARCH_LIMIT=20
FREE_ALLOWED_IMAGE_PROVIDERS=svg,mermaid,iconify,openverse,pexels
VIP_ALLOWED_IMAGE_PROVIDERS=pexels,unsplash,pixabay,openverse,nano_banana,openai_image,mermaid,iconify,local_meme_template,imgflip,giphy,bing_meme,svg
VIP_MAX_CONCURRENT_RUNS=3
VIP_MAX_ASSET_SLOTS_PER_ARTICLE=13
ADMIN_MEMBERSHIP_BYPASS_ENABLED=true
```

当前实现仍兼容旧配置：

- `STRIPE_PRICE_PRO`
- `STRIPE_PRICE_PREMIUM`

但新 VIP 购买入口使用 `STRIPE_PRICE_VIP_MONTHLY`、`STRIPE_PRICE_VIP_YEARLY`、`STRIPE_PRICE_VIP_LIFETIME`。

## 6. 已执行验证

截至本文档更新时已执行：

- 后端新增测试：`backend/.venv/bin/python -m pytest tests/test_vip_membership.py`
  - 结果：8 passed。
- 后端全量测试：`backend/.venv/bin/python -m pytest`
  - 结果：60 passed。
- 后端 lint：`backend/.venv/bin/ruff check app tests`
  - 结果：All checks passed。
- 前端新增测试：`npm run test:unit -- src/api/billing.test.ts`
  - 结果：2 passed。
- 前端全量单元测试：`npm run test:unit`
  - 结果：17 passed。
- 前端构建：`npm run build`
  - 结果：通过。
- Alembic 迁移演练：
  - 命令：`DATABASE_URL=sqlite+aiosqlite:////private/tmp/aiac-vip-membership-final-2.sqlite .venv/bin/alembic upgrade head`
  - 结果：通过，已执行到 `20260521_0004`。
- 浏览器端到端验收：
  - 命令：`node output/playwright/vip-membership/e2e.mjs`
  - 结果：通过。
  - 覆盖：免费用户 provider 限制、免费会员中心、管理员授予永久 VIP、VIP 全 provider 可用、VIP 会员中心不限次数、VIP 创建创作任务、后台会员用量和 Webhook 失败入口。
  - 截图：
    - `output/playwright/vip-membership/01-free-provider-restrictions.png`
    - `output/playwright/vip-membership/02-free-billing.png`
    - `output/playwright/vip-membership/03-admin-grant-vip.png`
    - `output/playwright/vip-membership/04-vip-all-providers.png`
    - `output/playwright/vip-membership/05-vip-billing-unlimited.png`
    - `output/playwright/vip-membership/06-vip-created-run.png`
    - `output/playwright/vip-membership/07-admin-usage-and-webhook.png`

## 7. 已知限制

- 当前本地验收不具备真实 Stripe test mode key，因此浏览器验证会验证后端和前端会员链路；真实付款仍需要配置 Stripe test key、price 和 webhook secret 后再跑 Stripe Checkout。
- Customer Portal 需要用户先创建过 Stripe Customer；未购买前点击会返回 `stripe_customer_missing`。
- 退款和争议事件目前按 `source_id` 尝试撤销永久会员授权，复杂支付场景仍建议后台人工复核。

## 8. 下一步建议

- 配置 Stripe test mode 的三个 VIP Price。
- 使用 Stripe CLI 转发 webhook 到本地后端，验证真实签名和真实事件 payload。
- 增加后台 webhook 失败重试按钮。
- 将 provider 的真实成本估算接入 `estimated_cost_usd`。
