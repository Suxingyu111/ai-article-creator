# VIP 会员体系设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：免费用户与 VIP 用户分层、文章生成次数限制、图片来源权限、管理员豁免、月度/年度/永久会员、Stripe 支付与权益同步、前后端接口、后台管理、审计和后续扩展
- 创建日期：2026-05-21
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-21 | Review | 根据当前会员需求创建正式设计文档，覆盖免费用户、VIP 会员、管理员豁免、使用次数限制、图片来源限制、月度/年度/永久会员、Stripe 同步和扩展权益设计。 |
| v0.2 | 2026-05-21 | Approved | 用户明确要求根据当前设计方案文档开发实现全部功能，设计进入执行状态；实现范围覆盖会员策略服务、Stripe Checkout/Portal/Webhook、管理员授权、前端会员中心、provider 权限体验、接口文档、状态文档、自动化测试和浏览器验收。 |

## 1. 背景与目标

### 1.1 背景

当前 AI 图文创作平台已经完成文章生成、配图规划、多来源图片生成、素材落库、编辑器预览、人机协作和用户模块的主要能力。

现有项目已经具备会员体系的基础模型和入口：

- `users`：保存用户角色、状态和账号信息。
- `subscriptions`：保存用户订阅计划、Stripe customer 和 subscription 信息。
- `user_entitlements`：保存用户功能权益。
- `quota_balances`：保存周期性额度余额。
- `quota_transactions`：保存额度变更流水。
- `stripe_events`：保存 Stripe webhook 事件处理状态。

现有创作入口已经在创建文章任务前做两类限制：

- 校验用户选择的图片 provider 是否具备对应权益。
- 消耗 `article_generation` 文章生成额度。

现有图片服务已经支持多来源 provider，包括：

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

因此，本次会员设计不需要新建一套割裂的权限系统，而应该基于当前用户、订阅、权益、额度和图片 provider 策略继续收敛。

### 1.2 设计目标

本设计目标是建立一套清晰、可商业化、可审计、可扩展的 VIP 会员体系。

核心目标：

- 用户分为免费用户和 VIP 会员。
- 免费用户限制文章生成次数。
- VIP 会员不限制文章生成次数。
- 免费用户只能使用几乎不需要成本或成本极低的图片来源。
- VIP 会员可以使用所有图片生成来源。
- 管理员不受会员、额度和图片来源限制，可以使用全部功能。
- VIP 支持月度会员、年度会员和永久会员。
- Stripe 负责真实支付、订阅和账单门户，系统内部负责最终权益判定。
- 所有会员权益变更、额度调整、管理员操作和 webhook 处理都可审计。

### 1.3 非目标

首批不包含以下能力：

- 企业团队版、席位计费、组织级账单和团队共享额度。
- 订阅外单独购买额度包。
- 多币种价格实验、优惠券系统和复杂促销活动。
- 代理商、分销、邀请返佣和渠道结算。
- 完整财务报表、税务自动化和发票本地化。
- 面向第三方开发者的 API token 计费。

这些能力可以在 VIP 会员主链路稳定后单独设计。

## 2. 设计依据

### 2.1 项目内依据

当前项目已有能力：

- 用户模块已经完成注册、登录、会话、CSRF、管理员后台和配额基础能力。
- `QuotaService` 已经提供 `ensure_feature_allowed()`、`ensure_visual_preferences_allowed()` 和 `consume_quota()`。
- `ArticleRunService.create_run()` 已经在任务创建前校验图片偏好并消耗文章生成额度。
- `ImageServiceStrategy` 已经可以根据 `context.user_plan`、fallback policy、provider policy、额度和配置决定 provider 链路。
- 图片来源优化设计已经明确 `ProviderPolicy.required_entitlements`、`quota_key`、`cost_tier` 和 `FallbackPolicy.free_user_chain` / `premium_user_chain`。
- 前端已有 `/billing` 会员中心、`QuotaPanel` 额度面板和管理员用户管理入口。

### 2.2 外部依据

本设计基于 Context7 和公开官方文档核验：

- Stripe Products and Prices 支持 one-time price 和 recurring price。同一服务按不同周期售卖时，推荐为同一 product 创建多个 recurring price，例如 monthly 和 yearly。
- Stripe Checkout subscription 模式适合月度和年度会员购买。
- Stripe Checkout payment 模式适合一次性付款的永久会员。
- Stripe Customer Portal 适合让用户自助管理支付方式、发票、订阅升级降级和取消订阅。
- Stripe webhook 应处理 `checkout.session.completed`、`customer.subscription.updated`、`customer.subscription.deleted`、`invoice.paid`、`invoice.payment_failed` 等事件，不能只依赖支付成功跳转页。
- Stripe Entitlements 的 `lookup_key` 可以作为系统内部功能权益同步依据，`entitlements.active_entitlement_summary.updated` 表示客户权益摘要发生变化。
- OWASP Authorization Cheat Sheet 建议默认拒绝、最小权限、集中授权检查，并在每次请求中进行权限校验。
- Pexels、Unsplash、Pixabay、Openverse、Iconify 等图片来源即使免费，也有 API 限额、署名、缓存、授权或服务条款约束，不能简单等同于零成本无限使用。

## 3. 会员分层

### 3.1 用户类型

| 类型 | 后端角色 | 会员层级 | 限制策略 | 说明 |
| --- | --- | --- | --- | --- |
| 免费用户 | `user` | `free` | 限次数、限图片来源 | 默认注册用户。 |
| VIP 月度会员 | `user` | `vip` + `monthly` | 不限文章生成次数，开放全部图片来源 | Stripe recurring monthly。 |
| VIP 年度会员 | `user` | `vip` + `yearly` | 不限文章生成次数，开放全部图片来源 | Stripe recurring yearly。 |
| VIP 永久会员 | `user` | `vip` + `lifetime` | 不限文章生成次数，开放全部图片来源 | Stripe one-time payment 后内部永久授权。 |
| 管理员 | `admin` | 任意或无会员 | 不受会员限制 | 以角色为准，服务端实时豁免。 |

首版产品层级建议从当前 `free / pro / premium` 收敛为 `free / vip`。VIP 的差异只体现在付费周期上，而不是再拆成多个能力档位。

原因：

- 当前需求明确是免费用户和 VIP 会员两类。
- “VIP 不限次数 + 所有图片来源”已经是强差异，不需要首版引入复杂档位。
- 后续如果需要更细商业化，可以在 `vip` 下扩展 `vip_plus`、团队版或额度包，而不是首版增加认知负担。

### 3.2 VIP 付费周期

| 周期 | Stripe 模式 | 内部标识 | 权益到期 | 适用场景 |
| --- | --- | --- | --- | --- |
| 月度会员 | `mode=subscription` | `billing_cycle=monthly` | 取 Stripe subscription 当前周期结束时间 | 低门槛试用和短期订阅。 |
| 年度会员 | `mode=subscription` | `billing_cycle=yearly` | 取 Stripe subscription 当前周期结束时间 | 长期用户，建议价格有折扣。 |
| 永久会员 | `mode=payment` | `billing_cycle=lifetime` | 无自然到期时间 | 一次性买断用户。 |

永久会员不建议伪装成 100 年订阅。永久会员在账务语义上属于一次性付款后授予内部永久权益，退款、争议、风控或人工撤销时再回收权益。

## 4. 权益设计

### 4.1 免费用户权益

免费用户建议保留以下能力：

- 每月固定文章生成次数，建议首版沿用当前 `article_generation=5/月`。
- 基础导出能力，例如复制正文、导出 Markdown。
- 使用低成本或可控图片来源。
- 查看个人文章库和历史任务。
- 使用基础编辑器能力。

免费用户不应拥有：

- 无限文章生成。
- AI 生图。
- OpenAI Images 生图。
- Nano Banana 生图。
- 表情包外部搜索源。
- 高级导出。
- 高并发或优先队列。
- 高成本图片 provider fallback。

### 4.2 VIP 会员权益

VIP 会员首版建议包含：

- 不限文章生成次数。
- 使用所有图片来源。
- 使用 AI 生图来源，例如 `nano_banana` 和 `openai_image`。
- 使用图库、开放素材、表情包、图表、图标和 SVG 全部 provider。
- 使用 AI 编辑助手。
- 使用高级导出能力。
- 更高单篇图片数量上限。
- 更高单篇文章长度上限。
- 优先队列或更高并发。
- 历史版本长期保存。
- 图片授权、署名和素材包导出。

“不限次数”是产品承诺，但不代表没有平台级保护。VIP 仍应受以下系统保护：

- 单用户并发任务上限。
- 单任务最大图片 slot 数。
- 单任务最大正文长度。
- 单日异常高频风控阈值。
- 第三方 provider 熔断、冷却和失败降级。
- AI provider 配置缺失、限流或余额不足时降级。

这些限制属于平台稳定性和防滥用规则，不作为会员额度展示。

### 4.3 管理员权益

管理员具备：

- 不受文章生成次数限制。
- 不受图片 provider 权益限制。
- 不受普通会员到期状态限制。
- 可以使用全部生成、编辑、导出和后台能力。
- 可以为用户调整额度或授予内部权益。

管理员仍需要受以下约束：

- 必须登录且账号状态为 `active`。
- 管理员敏感操作必须写入 `admin_audit_logs`。
- 不能绕过内容安全、文件安全、第三方 API 安全和系统级限流。
- 不建议用普通创作接口隐式代替后台操作；后台代操作应有单独审计字段。

## 5. 图片来源权限设计

### 5.1 Provider 成本分组

| 分组 | Provider | 免费用户 | VIP | 管理员 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 受控本地 fallback | `svg` | 允许 | 允许 | 允许 | 成本最低，安全可控。 |
| 本地图表 | `mermaid` | 允许 | 允许 | 允许 | 依赖本地 CLI 或服务，成本较低。 |
| 开源图标 | `iconify` | 允许 | 允许 | 允许 | 建议缓存或自托管，降低公共 API 依赖。 |
| 开放授权素材 | `openverse` | 允许但限量 | 允许 | 允许 | 需要保留 license metadata。 |
| 免费图库 | `pexels`、`unsplash`、`pixabay` | 可选低额度开放 | 允许 | 允许 | 有 API 限额、署名、下载追踪或缓存要求。 |
| 本地表情包模板 | `local_meme_template` | 不建议首版开放 | 允许 | 允许 | 可控但需要模板治理。 |
| 外部表情包源 | `imgflip`、`giphy`、`bing_meme` | 禁止 | 允许 | 允许 | UGC、版权和安全风险更高。 |
| AI 生图 | `nano_banana`、`openai_image` | 禁止 | 允许 | 允许 | 直接产生模型成本。 |

免费用户的推荐默认链：

| visual_type | 免费用户链路 |
| --- | --- |
| `real_photo` | `openverse -> pexels -> svg` |
| `diagram` | `mermaid -> svg` |
| `chart` | `mermaid -> svg` |
| `icon` | `iconify -> svg` |
| `concept_svg` | `svg -> mermaid` |
| `generated_image` | `svg` |
| `humor_meme` | `svg` |

VIP 用户推荐默认链：

| visual_type | VIP 链路 |
| --- | --- |
| `real_photo` | `pexels -> unsplash -> pixabay -> openverse -> openai_image -> svg` |
| `generated_image` | `nano_banana -> openai_image -> svg` |
| `diagram` | `mermaid -> svg -> openai_image` |
| `chart` | `mermaid -> svg` |
| `icon` | `iconify -> svg` |
| `concept_svg` | `svg -> mermaid -> openai_image` |
| `humor_meme` | `local_meme_template -> imgflip -> giphy -> bing_meme -> openai_image` |

### 5.2 权益 key 设计

建议把具体 provider 权限抽象为稳定的 entitlement key：

| Entitlement | 说明 | 免费用户 | VIP |
| --- | --- | --- | --- |
| `basic_export` | 基础导出 | 是 | 是 |
| `advanced_export` | 高级导出 | 否 | 是 |
| `basic_image_sources` | 低成本图片来源 | 是 | 是 |
| `stock_search` | 图库和开放素材搜索 | 限量 | 是 |
| `meme_search` | 表情包来源 | 否 | 是 |
| `ai_image_generation` | AI 生图 | 否 | 是 |
| `priority_queue` | 优先队列 | 否 | 是 |
| `ai_edit_assistant` | AI 编辑助手 | 可限量或否 | 是 |
| `asset_pack_export` | 素材包导出 | 否 | 是 |

Provider 到 entitlement 的映射建议：

| Provider | Entitlement |
| --- | --- |
| `svg` | `basic_image_sources` |
| `mermaid` | `basic_image_sources` |
| `iconify` | `basic_image_sources` |
| `openverse` | `stock_search` |
| `pexels` | `stock_search` |
| `unsplash` | `stock_search` |
| `pixabay` | `stock_search` |
| `local_meme_template` | `meme_search` |
| `imgflip` | `meme_search` |
| `giphy` | `meme_search` |
| `bing_meme` | `meme_search` |
| `nano_banana` | `ai_image_generation` |
| `openai_image` | `ai_image_generation` |

## 6. 次数与额度设计

### 6.1 免费用户额度

免费用户仍采用 `QuotaBalance` 周期额度。

推荐首版额度：

| quota_type | 免费用户 | 说明 |
| --- | --- | --- |
| `article_generation` | 5/月 | 文章生成次数。 |
| `stock_search` | 20/月 | 免费图库和开放素材搜索次数。 |
| `ai_image_generation` | 0/月 | 免费用户不开放 AI 生图。 |
| `advanced_export` | 0/月 | 免费用户不开放高级导出。 |
| `ai_edit_assistant` | 0 或 3/月 | 可作为引导体验，首版可先设为 0。 |

免费额度扣减时机：

- `article_generation`：任务创建成功并准备派发前扣减。
- `stock_search`：实际调用外部图库 provider 前扣减，或按任务聚合扣减。
- `advanced_export`：发起高级导出任务时扣减。
- `ai_edit_assistant`：创建 AI 编辑建议时扣减。

失败返还策略：

- 任务创建后因系统错误未开始执行，可返还 `article_generation`。
- 用户主动取消已开始执行的任务，不自动返还。
- provider 因配置缺失、系统错误或第三方不可用而未产生有效结果时，可以不扣或返还对应 provider 额度。
- 所有返还必须写入 `quota_transactions`，不能只改余额。

### 6.2 VIP 不限次数实现方式

VIP 的“不限次数”建议不要用极大数字额度模拟，而是通过会员策略直接 bypass 用户可见额度。

推荐规则：

- `article_generation` 对 VIP 不扣减。
- `stock_search` 对 VIP 不扣减，但 provider 层仍记录调用次数和成本指标。
- `ai_image_generation` 对 VIP 不扣减，但仍记录 usage 和 estimated cost。
- 前端会员中心对 VIP 显示“不限”，而不是展示巨大剩余额度。
- 后台统计仍记录 VIP 实际使用量，用于成本分析和滥用检测。

系统仍可保留内部保护字段：

- `max_concurrent_runs`
- `max_asset_slots_per_article`
- `max_daily_runs_soft_guard`
- `provider_daily_cost_guard`
- `abuse_risk_level`

这些字段不作为普通额度展示。

### 6.3 管理员豁免

管理员不应通过写入一个 VIP 订阅来获得无限权益，而应通过服务端策略实时判断：

```text
if current_user.role == "admin":
    allow all membership gated features
    skip user quota consumption
    write audit or usage metadata when needed
```

原因：

- 管理员权限来自角色，不应依赖付费状态。
- 管理员可能需要测试到期、欠费、免费用户等场景。
- 管理员操作需要审计，而不是混在会员消费流水里。

## 7. 数据模型设计

### 7.1 PlanCode 调整

当前 `PlanCode` 为：

```python
class PlanCode(StrEnum):
    free = "free"
    pro = "pro"
    premium = "premium"
```

建议调整为：

```python
class PlanCode(StrEnum):
    free = "free"
    vip = "vip"
```

为了兼容历史数据，可以迁移：

| 旧 plan | 新 plan |
| --- | --- |
| `free` | `free` |
| `pro` | `vip` |
| `premium` | `vip` |

如果希望保留历史语义，也可以短期保留 `pro` 和 `premium` 枚举，但在会员策略层统一映射为 `vip`。首选方案是通过迁移收敛数据模型。

### 7.2 Subscription 增强

当前 `subscriptions` 已有：

- `user_id`
- `stripe_customer_id`
- `stripe_subscription_id`
- `plan`
- `status`
- `current_period_start`
- `current_period_end`

建议新增字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `billing_cycle` | string | `monthly`、`yearly`、`lifetime`。 |
| `source` | string | `stripe_subscription`、`stripe_payment`、`admin_grant`、`migration`。 |
| `stripe_price_id` | string/null | 当前 Stripe price。 |
| `stripe_product_id` | string/null | 当前 Stripe product。 |
| `stripe_checkout_session_id` | string/null | 首次购买 checkout session。 |
| `cancel_at_period_end` | bool | Stripe 订阅是否周期末取消。 |
| `ended_at` | datetime/null | 订阅结束时间。 |
| `lifetime_granted_at` | datetime/null | 永久会员授权时间。 |
| `admin_note` | string/null | 管理员授予或调整说明。 |

约束建议：

- 同一用户同一时间只能有一个 active VIP membership context。
- `stripe_subscription_id` 只适用于月度/年度订阅。
- `billing_cycle=lifetime` 时 `current_period_end` 可以为空。
- `status` 应能表达 `active`、`trialing`、`past_due`、`cancelled`、`expired`、`refunded`、`revoked`。

### 7.3 MembershipGrant

永久会员、管理员赠送、迁移补偿和特殊运营权益不完全等同于 Stripe subscription。建议新增 `membership_grants` 表，记录内部授权事实。

建议字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 授权记录 ID。 |
| `user_id` | string | 用户 ID。 |
| `plan` | string | `vip`。 |
| `billing_cycle` | string | `lifetime`、`monthly`、`yearly`、`trial`、`comp`。 |
| `source` | string | `stripe_payment`、`admin_grant`、`migration`、`promo`。 |
| `source_id` | string/null | Stripe payment、checkout session 或后台操作 ID。 |
| `starts_at` | datetime | 生效时间。 |
| `ends_at` | datetime/null | 结束时间，永久会员为空。 |
| `revoked_at` | datetime/null | 撤销时间。 |
| `revoked_reason` | string/null | 撤销原因。 |
| `metadata_json` | JSON | 支付、活动、迁移等上下文。 |

会员判定时按以下优先级合成：

1. 管理员角色豁免。
2. 未撤销且未过期的 `membership_grants`。
3. active 或 trialing 的 Stripe subscription。
4. 默认 free。

### 7.4 MembershipUsage

为了支持 VIP 不扣额度但仍做成本分析，建议新增 `membership_usage_events` 或复用现有 observability 表记录用量。

建议字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `user_id` | string | 用户 ID。 |
| `membership_tier` | string | `free`、`vip`、`admin`。 |
| `usage_type` | string | `article_generation`、`stock_search`、`ai_image_generation`、`ai_edit_assistant`。 |
| `provider` | string/null | 图片或 AI provider。 |
| `run_id` | string/null | 关联任务。 |
| `amount` | int | 用量数量。 |
| `estimated_cost_usd` | decimal/null | 估算成本。 |
| `metadata_json` | JSON | 额外上下文。 |
| `created_at` | datetime | 创建时间。 |

## 8. 会员策略服务设计

### 8.1 核心服务

新增 `MembershipPolicyService`，集中处理会员判定、权益、额度和管理员豁免。

职责：

- 获取当前用户会员上下文。
- 判断是否 VIP。
- 判断是否管理员无限制。
- 判断功能权益是否允许。
- 判断图片 provider 是否允许。
- 判断文章生成是否需要扣减。
- 为前端返回标准化会员快照。
- 为后台和审计返回用量元数据。

建议结构：

```python
class MembershipContext(BaseModel):
    user_id: str
    role: Literal["user", "admin"]
    tier: Literal["free", "vip", "admin"]
    plan: Literal["free", "vip"]
    billing_cycle: Literal["monthly", "yearly", "lifetime"] | None
    status: str
    unlimited_usage: bool
    allowed_entitlements: list[str]
    allowed_providers: list[str]
    current_period_end: datetime | None
    source: str
```

### 8.2 判定规则

```text
get_membership_context(user):
  if user.role == admin:
    return tier=admin, unlimited_usage=true, all_entitlements=true

  active_grant = find_active_membership_grant(user)
  if active_grant:
    return tier=vip, unlimited_usage=true

  active_subscription = find_active_subscription(user)
  if active_subscription.status in active/trialing:
    return tier=vip, unlimited_usage=true

  return tier=free, unlimited_usage=false
```

Provider 校验规则：

```text
assert_provider_allowed(user, provider):
  context = get_membership_context(user)
  if context.tier in admin/vip:
    allow
  if provider in free_allowed_providers:
    allow
  deny feature_forbidden
```

文章生成规则：

```text
assert_can_create_article(user):
  context = get_membership_context(user)
  if context.unlimited_usage:
    allow_without_quota
  consume article_generation quota
```

### 8.3 与现有 QuotaService 的关系

`QuotaService` 不应继续承担全部会员判定职责。建议拆分：

- `MembershipPolicyService`：决定是否允许、是否扣减、是否无限制。
- `QuotaService`：只负责额度余额、扣减、返还、调整和流水。
- `BillingService`：负责 Stripe Checkout、Portal、webhook、订阅和内部授权同步。

这样可以避免未来在 `ArticleRunService`、图片策略、导出、AI 编辑助手里重复写权限分支。

## 9. Stripe 支付与同步设计

### 9.1 Stripe Product 与 Price

推荐配置：

| Product | Price | 模式 | 内部映射 |
| --- | --- | --- | --- |
| `AI Article Creator VIP` | `VIP Monthly` | recurring month | `plan=vip, billing_cycle=monthly` |
| `AI Article Creator VIP` | `VIP Yearly` | recurring year | `plan=vip, billing_cycle=yearly` |
| `AI Article Creator VIP Lifetime` | `VIP Lifetime` | one-time | `plan=vip, billing_cycle=lifetime` |

所有 Stripe Price ID 应通过环境变量或后台配置管理：

- `STRIPE_PRICE_VIP_MONTHLY`
- `STRIPE_PRICE_VIP_YEARLY`
- `STRIPE_PRICE_VIP_LIFETIME`

### 9.2 Checkout

新增接口：

```http
POST /api/billing/checkout-sessions
```

请求体：

```json
{
  "plan": "vip",
  "billing_cycle": "monthly"
}
```

后端行为：

- 校验用户登录和 CSRF。
- 查找或创建 Stripe Customer。
- 根据 `billing_cycle` 选择 price。
- 月度/年度创建 `mode=subscription` Checkout Session。
- 永久会员创建 `mode=payment` Checkout Session。
- 写入 `client_reference_id=user_id` 和 `metadata.user_id`、`metadata.plan`、`metadata.billing_cycle`。
- 返回 `checkout_url`，前端跳转。

### 9.3 Customer Portal

新增接口：

```http
POST /api/billing/customer-portal-sessions
```

后端行为：

- 校验用户登录和 CSRF。
- 要求用户已有 `stripe_customer_id`。
- 创建 Customer Portal Session。
- 返回 portal URL。

普通用户只能打开自己的账单门户。管理员查看用户账单状态应走后台接口，不应直接代替用户打开 Portal。

### 9.4 Webhook

新增接口：

```http
POST /api/billing/stripe/webhook
```

必须要求：

- 使用 raw body 验证 `Stripe-Signature`。
- 所有事件先写入 `stripe_events`。
- 事件处理必须幂等。
- 已处理事件重复到达时直接返回成功。
- 处理失败记录 `error_message`，便于后台重试。

建议处理事件：

| 事件 | 处理 |
| --- | --- |
| `checkout.session.completed` | 绑定 customer、subscription 或 payment，创建初始订阅/永久授权。 |
| `customer.subscription.created` | 创建或更新订阅记录。 |
| `customer.subscription.updated` | 同步状态、周期、price、取消状态。 |
| `customer.subscription.deleted` | 标记订阅取消或过期，回退到 free，除非仍有永久授权。 |
| `invoice.paid` | 确认订阅续费成功，延长权益周期。 |
| `invoice.payment_failed` | 标记 `past_due`，提示用户更新支付方式。 |
| `charge.refunded` 或 `refund.created` | 对永久会员触发人工复核或自动撤销内部授权。 |
| `charge.dispute.created` | 冻结或人工复核高风险会员权益。 |
| `entitlements.active_entitlement_summary.updated` | 同步 Stripe entitlements 到 `user_entitlements`。 |

### 9.5 Stripe Entitlements 与内部权益

建议使用 Stripe Entitlements 做外部权益镜像，但系统最终判断仍以内表为准。

同步规则：

- Stripe feature `lookup_key` 与内部 entitlement key 保持一致。
- webhook 收到 entitlements 更新后，更新 `user_entitlements` 中 `source=stripe` 的记录。
- 永久会员和管理员赠送权益使用 `source=internal` 或 `source=admin`。
- 权益冲突时，最终有效权益由 `MembershipPolicyService` 合成。

## 10. 后端接口设计

### 10.1 会员快照

```http
GET /api/billing/membership
```

返回：

```json
{
  "tier": "vip",
  "plan": "vip",
  "billing_cycle": "yearly",
  "status": "active",
  "unlimited_usage": true,
  "current_period_end": "2027-05-21T00:00:00Z",
  "entitlements": ["basic_export", "advanced_export", "stock_search", "meme_search", "ai_image_generation"],
  "allowed_providers": ["pexels", "unsplash", "pixabay", "openverse", "nano_banana", "openai_image", "mermaid", "iconify", "local_meme_template", "imgflip", "giphy", "bing_meme", "svg"],
  "quotas": {
    "article_generation": {
      "mode": "unlimited",
      "used_value": 38
    }
  }
}
```

免费用户返回：

```json
{
  "tier": "free",
  "plan": "free",
  "billing_cycle": null,
  "status": "active",
  "unlimited_usage": false,
  "allowed_providers": ["svg", "mermaid", "iconify", "openverse", "pexels"],
  "quotas": {
    "article_generation": {
      "mode": "limited",
      "limit_value": 5,
      "used_value": 1,
      "remaining_value": 4,
      "period": "2026-05"
    }
  }
}
```

### 10.2 创建 Checkout Session

```http
POST /api/billing/checkout-sessions
```

权限：

- 登录用户。
- CSRF 校验。
- 管理员可测试创建，但生产环境建议管理员测试走 Stripe test mode 或后台模拟入口。

错误：

| code | HTTP | 说明 |
| --- | --- | --- |
| `invalid_billing_cycle` | 422 | 不支持的周期。 |
| `stripe_not_configured` | 503 | Stripe 未配置。 |
| `checkout_session_failed` | 502 | Stripe 创建失败。 |

### 10.3 创建 Customer Portal Session

```http
POST /api/billing/customer-portal-sessions
```

错误：

| code | HTTP | 说明 |
| --- | --- | --- |
| `stripe_customer_missing` | 409 | 当前用户还没有 Stripe customer。 |
| `stripe_not_configured` | 503 | Stripe 未配置。 |
| `portal_session_failed` | 502 | Stripe 创建失败。 |

### 10.4 管理员授予会员

```http
POST /api/admin/users/{user_id}/membership-grants
```

请求：

```json
{
  "plan": "vip",
  "billing_cycle": "lifetime",
  "ends_at": null,
  "reason": "早期种子用户永久会员"
}
```

行为：

- 只允许管理员。
- 写入 `membership_grants`。
- 写入 `admin_audit_logs`。
- 重新计算用户会员上下文。

### 10.5 管理员撤销会员

```http
POST /api/admin/users/{user_id}/membership-grants/{grant_id}/revoke
```

请求：

```json
{
  "reason": "退款后撤销永久会员"
}
```

行为：

- 只允许管理员。
- 不能绕过审计。
- 撤销后重新计算会员上下文。

## 11. 前端设计

### 11.1 会员中心

`/billing` 需要从当前静态卡片升级为真实会员中心。

应展示：

- 当前会员层级：免费、VIP 月度、VIP 年度、VIP 永久、管理员。
- 当前状态：active、trialing、past_due、cancelled、expired。
- 到期时间或永久会员标识。
- 文章生成额度：免费显示剩余次数，VIP 显示不限。
- 图片来源权限：免费显示可用来源，VIP 显示全部来源。
- 月度、年度、永久会员购买按钮。
- 已订阅用户展示打开账单门户按钮。
- 支付失败用户展示更新支付方式提示。

### 11.2 新建创作页

新建页需要根据会员快照限制图片偏好选项：

- 免费用户不可选的 provider 禁用并显示升级提示。
- VIP 用户可选择全部 provider。
- 管理员可选择全部 provider，并显示管理员模式提示。
- 如果用户输入的旧任务或 URL 参数包含不可用 provider，后端仍必须拒绝，前端只做体验优化。

### 11.3 额度面板

免费用户：

- 展示 `剩余 / 总量`。
- 额度不足时展示升级入口。

VIP 用户：

- 展示“不限”。
- 可以展示本月已生成数量，但不能让用户误以为有上限。

管理员：

- 展示“管理员无限制”。
- 可以展示测试环境提示或用量统计。

### 11.4 管理后台

管理员后台用户详情页需要新增：

- 当前会员状态。
- Stripe customer ID。
- Stripe subscription ID。
- 当前周期结束时间。
- 永久授权记录。
- 内部授权记录。
- 额度余额和使用流水。
- 管理员授予或撤销会员入口。
- webhook 处理错误和重试入口。

## 12. 创作流程接入

### 12.1 创建文章任务

创建任务时的顺序：

1. 校验登录态和账号状态。
2. 获取 `MembershipContext`。
3. 校验 `visual_preference` 中所有 provider 是否允许。
4. 校验系统级保护，例如并发任务、最大 slot 数。
5. 免费用户扣减 `article_generation`。
6. VIP 和管理员不扣减用户可见额度，但记录 usage。
7. 创建 `Article` 和 `ArticleRun`。
8. 派发任务。

### 12.2 图片 provider 执行

图片 provider 执行时：

- 免费用户只能进入免费 fallback chain。
- VIP 和管理员进入完整 fallback chain。
- 高风险内容仍触发安全链路，不因 VIP 或管理员跳过。
- Provider 不可用、配置缺失、限流或失败时按现有 FailureAwareFallback 降级。
- AI 生图 provider 调用必须记录 usage 和 estimated cost。

### 12.3 AI 编辑助手和导出

后续 AI 编辑助手、素材调整和高级导出也应统一接入 `MembershipPolicyService`：

- 免费用户默认不开放或小额度试用。
- VIP 不限或高上限开放。
- 管理员全部开放。

## 13. 状态与边界

### 13.1 订阅状态映射

| Stripe 状态 | 内部状态 | 权益 |
| --- | --- | --- |
| `trialing` | `trialing` | 可按 VIP 开放。 |
| `active` | `active` | VIP 开放。 |
| `past_due` | `past_due` | 可设置宽限期，宽限期后回退 free。 |
| `canceled` / `cancelled` | `cancelled` | 周期结束后回退 free。 |
| `unpaid` | `past_due` 或 `expired` | 建议回退 free。 |
| 永久付款成功 | `active` | 永久 VIP。 |
| 永久付款退款 | `refunded` | 撤销永久 VIP。 |
| 管理员撤销 | `revoked` | 回退到其他有效权益或 free。 |

### 13.2 到期与降级

降级时：

- 不删除历史文章。
- 不删除历史图片素材。
- 不影响已生成内容访问。
- 新任务按当前权益限制。
- 已在运行中的任务原则上按创建时会员快照继续执行。
- 用户在 VIP 时创建的任务，如果执行中会员到期，不应中途失败；但新建任务必须按新权益。

### 13.3 会员快照

建议在 `article_runs.input_json` 或 `state_json` 中记录创建时会员快照：

```json
{
  "membership": {
    "tier": "vip",
    "billing_cycle": "monthly",
    "unlimited_usage": true,
    "allowed_providers": ["..."],
    "snapshot_at": "2026-05-21T00:00:00Z"
  }
}
```

用途：

- 复盘为什么当时允许某个 provider。
- 处理执行中会员状态变化。
- 成本统计按任务创建时会员层级归因。

## 14. 安全、审计与风控

### 14.1 授权原则

- 服务端统一判定，前端只做展示和禁用。
- 默认拒绝，只有明确 entitlement 或管理员豁免才允许。
- 管理员豁免不能跳过内容安全和第三方服务安全。
- 所有会员变更必须可追踪。

### 14.2 审计日志

必须审计：

- 管理员授予会员。
- 管理员撤销会员。
- 管理员调整额度。
- Stripe webhook 处理失败。
- 永久会员退款后撤销权益。
- 管理员以无限制模式创建任务。

建议审计字段：

- actor_user_id
- target_user_id
- action
- before_json
- after_json
- reason
- request_id
- created_at

### 14.3 防滥用

VIP 不限次数容易带来成本风险，需要系统级保护：

- 单用户并发任务上限。
- 单用户短时间任务创建频率上限。
- 单篇文章最大图片数量。
- AI 生图每日软保护阈值。
- 第三方 provider 成本和错误率监控。
- 异常用户进入风控待复核状态。

这些保护不应在前端表现为“会员额度”，而应作为安全和稳定性策略。

## 15. 配置项

建议新增配置：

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

正式实现时，应优先沿用现有 `Settings`、`IMAGE_PROVIDER_POLICY_CONFIG` 和 `IMAGE_FALLBACK_POLICY_CONFIG`，避免配置分散。

## 16. 实施批次

### 16.1 第一批：会员策略收敛

目标：

- 新增 `MembershipPolicyService`。
- 收敛 `free / vip / admin` 会员上下文。
- 修改文章创建前的额度和 provider 校验。
- VIP 不扣 `article_generation`，管理员不扣额度。
- 前端会员快照和额度面板支持“不限”。

验收：

- 免费用户额度不足时无法创建任务。
- VIP 用户额度为 0 时仍可创建任务。
- 管理员无会员记录时仍可创建任务。
- 免费用户不能选择 AI 生图和外部表情包 provider。
- VIP 和管理员可以选择全部 provider。

### 16.2 第二批：Stripe Checkout、Portal 和 Webhook

目标：

- 新增 Checkout Session 接口。
- 新增 Customer Portal Session 接口。
- 新增 Stripe webhook 处理。
- 同步月度/年度订阅状态。
- 支持永久会员一次性付款后授权。

验收：

- 月度购买成功后用户变为 VIP。
- 年度购买成功后用户变为 VIP。
- 永久会员付款成功后获得 lifetime VIP。
- 订阅取消或过期后回退 free。
- 支付失败进入 past_due，并提示用户更新支付方式。
- Webhook 重复投递不会重复创建授权。

### 16.3 第三批：管理员会员管理

目标：

- 后台展示用户会员详情。
- 支持管理员授予和撤销内部会员。
- 支持查看 webhook 处理失败。
- 支持查看 VIP 用量和成本统计。

验收：

- 管理员授予 lifetime VIP 后用户立即获得 VIP 权益。
- 管理员撤销后用户回退到其他有效权益或 free。
- 所有操作写入审计日志。

### 16.4 第四批：扩展权益

目标：

- AI 编辑助手接入会员策略。
- 高级导出接入会员策略。
- 图片数量、文章长度、优先队列接入会员策略。
- 增加成本看板和异常使用提醒。

验收：

- 免费用户被正确引导升级。
- VIP 用户完整使用扩展能力。
- 管理员可以测试全部扩展能力。

## 17. 测试与验证计划

### 17.1 后端测试

应补充：

- `MembershipPolicyService` 单元测试。
- 免费用户额度扣减和额度不足测试。
- VIP 不扣额度测试。
- 管理员豁免测试。
- Provider 权益校验测试。
- Stripe webhook 幂等测试。
- 永久会员授权和退款撤销测试。
- 管理员授予和撤销会员审计测试。

### 17.2 前端测试

应补充：

- 会员中心展示免费/VIP/管理员状态。
- 购买按钮按月度、年度、永久跳转正确接口。
- 免费用户 provider 选项禁用。
- VIP provider 选项全部可选。
- 额度面板对 VIP 显示“不限”。
- 支付失败状态显示账单门户入口。

### 17.3 浏览器验收

应覆盖：

- 免费用户注册后进入新建页，只能选择免费 provider。
- 免费用户创建任务消耗额度。
- 免费用户额度耗尽后创建任务失败并展示升级入口。
- VIP 用户选择全部 provider 并完成文章生成。
- 管理员无订阅记录仍可选择全部 provider 并完成文章生成。
- 会员中心可以发起月度、年度、永久购买。
- 已订阅用户可以打开账单门户。

### 17.4 Stripe 本地验证

建议使用 Stripe CLI：

```bash
stripe listen --forward-to localhost:8000/api/billing/stripe/webhook
stripe trigger checkout.session.completed
stripe trigger invoice.paid
stripe trigger invoice.payment_failed
```

真实 Checkout 需要在 Stripe test mode 使用测试卡验证。

## 18. 已知风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| VIP 不限次数造成成本失控 | AI 和图片 provider 成本异常 | 保留系统级并发、频率、provider 成本 guard 和后台监控。 |
| Stripe webhook 延迟或失败 | 付款后权益未及时生效 | 支付成功页主动刷新会员状态，后台支持 webhook 重试。 |
| 永久会员退款后仍保留权益 | 收入损失 | 处理 refund/dispute 事件，并支持人工复核撤销。 |
| 免费图库被滥用 | API 限额耗尽 | 免费用户限制 `stock_search`，provider 层缓存和熔断。 |
| 前端禁用被绕过 | 越权使用 provider | 后端 `MembershipPolicyService` 作为权威校验。 |
| 历史 `pro/premium` 数据兼容 | 老数据显示异常 | 迁移或策略层映射为 `vip`。 |
| 管理员豁免缺少审计 | 难以追踪后台行为 | 管理员无限制模式写 usage metadata 和 audit log。 |

## 19. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-21 | v0.1 | 创建 VIP 会员体系 Review 版设计文档。 |
| 2026-05-21 | v0.2 | 根据用户确认切换为 Approved，并进入完整开发实现。 |
