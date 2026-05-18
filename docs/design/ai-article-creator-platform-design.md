# AI 图文创作平台总体设计方案

## 版本记录

| 版本 | 日期 | 负责人 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-18 | Codex | 创建首版总体设计方案，覆盖产品范围、技术架构、智能体工作流、配图策略、会员体系、可观测性、部署与验收标准。 |

## 1. 项目背景与目标

### 1.1 项目定位

本项目是一个面向中文自媒体创作者的 AI 图文创作平台。平台通过多智能体协作、多模态内容生成和 Human-in-the-loop 人机协作机制，帮助用户从一个选题出发，完成标题、大纲、正文、配图、编辑和导出的完整创作流程。

平台首版聚焦“单篇图文长文创作”这一高频场景，不追求一开始覆盖所有内容形态，而是优先把一篇文章从想法到成稿的链路做顺、做稳、做可观察、做可计费。

### 1.2 目标用户

首版目标用户为个人自媒体创作者，包括但不限于：

- 公众号、博客、LinkedIn、Medium 等平台的图文长文作者。
- 需要持续生产知识型、观点型、营销型文章的个人创作者。
- 希望 AI 辅助选题、标题、结构、正文和配图，但仍希望保留关键创作控制权的用户。

首版不优先面向企业团队、内容代运营机构和多人审批场景。这些场景会在后续团队版或机构版中扩展。

### 1.3 核心目标

- 让用户只输入一个选题，就能启动完整创作流程。
- 通过 5 个智能体协作完成标题、大纲、正文和配图规划。
- 通过流式输出让用户实时看到 AI 创作过程，而不是等待黑盒结果。
- 在标题选择、大纲编辑和正文后局部优化阶段引入人机协作。
- 提供多种配图策略，覆盖图库图片、流程图、图标、表情包、SVG 概念图和 AI 生图。
- 集成 Stripe 订阅和会员配额，实现可商业化的国际版产品闭环。
- 通过智能体执行日志和统计分析，让创作过程可追踪、可分析、可优化。

### 1.4 MVP 成功标准

首版 MVP 成功标准如下：

- 用户可以注册登录并拥有个人文章库。
- 用户可以输入一个中文选题并创建图文创作任务。
- 系统可以流式展示 5 个智能体的执行过程。
- 用户可以在标题阶段选择或编辑标题。
- 用户可以在大纲阶段编辑并确认大纲。
- 系统可以生成完整正文，并为文章规划和生成配图。
- 用户可以在最终编辑器中进行局部重写、替换配图和调整内容。
- 用户可以复制富文本、导出 Markdown、导出 HTML，并下载素材包。
- 免费用户和 VIP 用户拥有不同额度和配图权限。
- 管理后台可以查看用户、订阅、配额、任务状态、智能体耗时、成功率和失败原因。

## 2. 产品范围

### 2.1 首版包含范围

首版需要包含以下能力：

- 个人账号体系。
- 单篇图文长文创作。
- 选题输入和创作参数配置。
- 多智能体协作创作工作流。
- 标题选择 Human-in-the-loop。
- 大纲编辑 Human-in-the-loop。
- 正文生成、局部重写和最终编辑。
- 多策略配图，包括 Pexels、Mermaid、Iconify、SVG 概念图、GIPHY、Nano Banana。
- Stripe 国际支付订阅。
- 免费、Pro、Premium 三档会员。
- 文章额度、AI 生图额度、图库搜索额度和导出能力控制。
- 创作任务实时事件流。
- 智能体执行日志与基础统计。
- 基础管理后台。
- Docker 云主机部署方案。

### 2.2 首版不包含范围

首版暂不实现以下能力：

- 团队空间、多人协作和团队账单。
- 多平台一键直发，例如公众号、WordPress、Medium。
- 复杂审批流和企业权限模型。
- 批量矩阵内容生产。
- 订阅外加购包、团队席位和超额付费。
- 自建复杂 BI 系统。
- 深度 SEO 竞争分析。
- 原生移动端 App。

这些能力需要在核心创作链路稳定后分阶段规划。

## 3. 总体架构

### 3.1 技术栈选择

| 层级 | 技术 | 说明 |
| --- | --- | --- |
| 后端 Web 框架 | FastAPI | 提供 REST API、SSE、Stripe webhook、后台 API。 |
| 数据校验 | Pydantic v2 | 请求、响应、配置、智能体结构化输出校验。 |
| 数据库 | MySQL 8 | 存储用户、文章、版本、会员、配额、素材和日志。 |
| ORM 与迁移 | SQLAlchemy 2.x + Alembic | 统一数据模型、事务和数据库迁移。 |
| 缓存与队列依赖 | Redis | 任务事件流、额度快速校验、分布式锁、异步任务队列。 |
| 异步任务 | arq | 基于 asyncio 和 Redis 的任务队列，适合外部 API I/O 密集任务。 |
| AI 工作流 | LangGraph Python | 状态化、多节点、可中断、可恢复、可流式的智能体工作流。 |
| LLM 适配 | LangChain 可选 | 用于模型适配、工具调用、结构化输出，不作为主工作流引擎。 |
| 文本模型 | OpenAI | 负责选题理解、标题、大纲、正文和策略决策。 |
| 图片生成 | Gemini Nano Banana | 负责 AI 生图能力。 |
| 前端框架 | Vue 3 + Vite + TypeScript | 构建单页应用、实时创作工作台和后台。 |
| 前端状态 | Pinia | 管理用户态、创作任务、事件流、编辑器状态。 |
| UI 组件 | Element Plus | 快速构建表单、表格、弹窗、后台页面。 |
| 编辑器 | Tiptap | 存储 Tiptap JSON，支持块级图文编辑和后续扩展协作。 |
| 支付 | Stripe Checkout + Customer Portal + Webhook + Entitlements | 实现订阅、账单管理、权限同步。 |
| 对象存储 | S3 兼容存储 | 保存图片、SVG、导出包和长期访问素材。 |
| 可观测 | AOP 装饰器 + OpenTelemetry + 可选 LangSmith | 内置业务观测优先，LangSmith 作为可选调试能力。 |

### 3.2 架构分层

系统分为以下层级：

- 前端应用层：创作工作台、文章库、会员中心、基础后台。
- API 接入层：FastAPI 路由、鉴权、权限检查、请求校验、错误标准化。
- 创作编排层：LangGraph 工作流、智能体节点、Human-in-the-loop 中断恢复。
- AI 能力层：OpenAI 文本生成、Gemini 图片生成、结构化输出、模型重试。
- 素材策略层：图库、图表、图标、表情包、SVG、AI 生图等 provider 策略。
- 会员配额层：Stripe 订阅同步、Entitlements、内部额度规则、用量流水。
- 数据持久层：MySQL 业务数据、Redis 事件和缓存、对象存储素材文件。
- 可观测层：智能体日志、任务指标、失败分析、用户活跃度和管理后台。

### 3.3 LangGraph 与 LangChain 的职责边界

本项目推荐使用 LangGraph 作为主工作流引擎，原因是平台天然需要：

- 多节点智能体协作。
- 长时任务执行。
- 流式输出。
- Human-in-the-loop 中断和恢复。
- 工作流状态持久化。
- 节点级重试和失败恢复。
- 后续可视化和调试。

LangChain 不建议作为工作流核心。LangChain 可以用于：

- 统一调用不同模型 provider。
- 封装工具调用。
- 处理结构化输出。
- 复用 prompt、parser、tool abstraction。

职责边界如下：

| 能力 | 推荐归属 | 说明 |
| --- | --- | --- |
| 创作节点编排 | LangGraph | 定义节点、边、中断、恢复、状态流转。 |
| 智能体状态 | LangGraph State | 保存标题、大纲、正文、素材规划、用户确认结果。 |
| 模型调用 | 内部 AIClient + 可选 LangChain | 统一超时、重试、成本记录、结构化输出。 |
| 工具调用 | LangChain Tool 或自定义 Tool | Pexels、Iconify、Mermaid、GIPHY、Nano Banana。 |
| 流式事件 | LangGraph stream + Redis Stream + SSE | 前端实时展示创作过程。 |
| 可观测 | 内部日志 + OpenTelemetry + 可选 LangSmith | 业务指标落 MySQL，trace 可选外部平台。 |

## 4. 核心创作流程

### 4.1 5 个智能体设计

首版包含 5 个核心智能体：

| 智能体 | 职责 | 输入 | 输出 |
| --- | --- | --- | --- |
| 选题理解 Agent | 理解用户选题、目标读者、内容类型、风格和平台约束。 | 用户选题、写作参数、会员能力。 | 创作 brief、读者画像、文章目标、语气风格。 |
| 标题 Agent | 生成多组标题并解释策略。 | 创作 brief、平台类型、目标读者。 | 候选标题列表、标题评分、推荐标题。 |
| 大纲 Agent | 生成结构化大纲和章节意图。 | 已确认标题、创作 brief。 | 章节结构、每节目标、论点、素材需求。 |
| 正文 Agent | 按大纲分段生成正文。 | 已确认大纲、风格约束、上下文摘要。 | Tiptap JSON 草稿、段落文本、局部重写建议。 |
| 配图规划 Agent | 为文章和章节规划配图方式。 | 标题、大纲、正文摘要、会员权限。 | 配图意图、策略选择、素材查询词、图表描述。 |

### 4.2 工作流主线

完整流程如下：

1. 用户输入选题和创作参数。
2. 后端创建 `article_run`，保存初始任务状态。
3. worker 启动 LangGraph 工作流。
4. 选题理解 Agent 输出创作 brief。
5. 标题 Agent 生成标题候选。
6. 工作流触发 `hitl.required`，等待用户选择或编辑标题。
7. 用户提交标题，后端调用 LangGraph resume。
8. 大纲 Agent 生成结构化大纲。
9. 工作流再次触发 `hitl.required`，等待用户编辑大纲。
10. 用户提交大纲，后端调用 LangGraph resume。
11. 正文 Agent 按章节流式生成正文。
12. 配图规划 Agent 根据正文摘要生成配图计划。
13. 素材策略层并发执行图库搜索、图表生成、图标搜索、SVG 生成或 AI 生图。
14. 正文和素材写入文章版本。
15. 工作流发送 `run.completed`。
16. 用户进入最终编辑器，执行局部重写、换图、导出。

### 4.3 状态流转

`article_run` 建议包含以下状态：

| 状态 | 说明 |
| --- | --- |
| `created` | 任务已创建，尚未开始执行。 |
| `running` | 智能体正在执行。 |
| `waiting_title` | 等待用户确认标题。 |
| `waiting_outline` | 等待用户编辑大纲。 |
| `generating_body` | 正在生成正文。 |
| `generating_assets` | 正在搜索或生成素材。 |
| `completed` | 已完成文章草稿和素材生成。 |
| `failed` | 任务失败。 |
| `cancelled` | 用户取消任务。 |

### 4.4 流式输出要求

前端需要实时展示：

- 当前正在执行的智能体。
- 智能体阶段说明。
- 标题候选逐步出现。
- 大纲结构逐步出现。
- 正文 token 或段落级增量。
- 配图规划和素材结果。
- 错误、重试和恢复状态。

流式输出不应只展示最终内容，还应展示 AI 的过程状态，让用户感觉平台正在协作创作，而不是后台黑盒生成。

## 5. Human-in-the-loop 设计

### 5.1 设计原则

Human-in-the-loop 的目标不是让用户参与每一步，而是在最影响文章质量的关键节点引入人工判断。首版采用“两处强暂停 + 一处弱协作”的设计：

- 强暂停 1：标题选择。
- 强暂停 2：大纲编辑。
- 弱协作 3：正文完成后的局部重写和换图。

这样既能提升可控性，也不会让流程过度碎片化。

### 5.2 标题确认阶段

标题 Agent 输出 5 到 10 个候选标题，每个标题包含：

- 标题文本。
- 风格标签，例如观点型、教程型、盘点型、故事型。
- 推荐理由。
- 预估吸引力评分。
- 与选题匹配度评分。

用户可以：

- 直接选择一个标题。
- 手动编辑某个标题后确认。
- 要求重新生成一批标题。
- 调整标题风格后重新生成。

确认后，系统保存 `selected_title` 和 `title_feedback`，并恢复 LangGraph 工作流。

### 5.3 大纲编辑阶段

大纲 Agent 输出结构化大纲，建议包括：

- 引言目标。
- 章节标题。
- 每节核心观点。
- 每节建议字数。
- 每节配图需求。
- 结尾方式。

用户可以：

- 调整章节顺序。
- 删除章节。
- 新增章节。
- 修改章节标题和观点。
- 要求 AI 重新生成局部大纲。

确认后，系统保存 `approved_outline`，正文 Agent 只能基于确认后的大纲继续写作。

### 5.4 正文后协作阶段

正文完成后不再强制暂停工作流，但编辑器需要提供以下操作：

- 选中段落并要求重写。
- 修改语气，例如更专业、更口语、更犀利、更克制。
- 扩写或压缩段落。
- 替换某个章节配图。
- 重新生成某个 Mermaid 图。
- 重新生成某张 AI 图片。

该阶段属于用户侧编辑增强能力，不阻塞主生成链路。

## 6. 配图策略设计

### 6.1 策略模式抽象

配图能力通过策略模式实现。建议定义统一接口：

```python
class IllustrationStrategy:
    provider: str

    async def available(self, user, intent) -> bool:
        ...

    async def plan(self, intent) -> dict:
        ...

    async def generate_or_search(self, intent) -> list[AssetCandidate]:
        ...

    async def validate(self, candidate) -> AssetValidationResult:
        ...

    async def persist(self, candidate) -> PersistedAsset:
        ...
```

策略选择器根据以下因素选择 provider：

- 用户会员等级。
- 用户配额余额。
- 文章类型。
- 章节内容。
- 配图意图。
- 成本预算。
- provider 可用性。
- 合规和归因要求。

### 6.2 配图意图模型

配图规划 Agent 为每个配图点输出 `visual_intent`：

| 字段 | 说明 |
| --- | --- |
| `slot` | 配图位置，例如封面、章节插图、流程图。 |
| `purpose` | 配图目的，例如解释流程、增强情绪、展示概念。 |
| `preferred_strategy` | 推荐策略，例如 `pexels`、`mermaid`、`iconify`。 |
| `query` | 搜索词或生成提示词。 |
| `style` | 视觉风格。 |
| `aspect_ratio` | 图片比例。 |
| `must_include` | 必须包含的元素。 |
| `must_avoid` | 必须避免的元素。 |
| `fallback_strategies` | 候选降级策略。 |

### 6.3 Pexels 图库策略

适用场景：

- 生活方式、办公、人物、城市、自然、商业场景等真实照片。
- 文章封面和情绪氛围图。

权限建议：

- 免费用户可使用低频搜索和有限下载。
- Pro/Premium 用户拥有更高搜索额度。

合规要求：

- 保存 Pexels 原始 URL。
- 保存摄影师名称和摄影师链接。
- 前端展示必要来源信息。
- 注意 API 限流，不把搜索结果无限缓存为自有图库。

### 6.4 Mermaid 流程图策略

适用场景：

- 流程解释。
- 架构图。
- 决策树。
- 对比关系。
- 步骤型教程。

生成方式：

- AI 生成 Mermaid 代码。
- 后端校验 Mermaid 文本。
- 前端渲染或后端渲染为 SVG/PNG。
- 失败时返回可编辑 Mermaid 源码。

安全要求：

- 禁止任意 HTML。
- 禁止脚本注入。
- 限制图表大小和节点数量。

### 6.5 Iconify 图标策略

适用场景：

- 章节卡片图标。
- 流程节点图标。
- 概念关键词图标。
- 列表视觉增强。

实现方式：

- 根据关键词调用 Iconify 搜索。
- 返回图标集、图标名、SVG 数据或前端图标引用。
- 优先使用稳定图标集。

权限建议：

- 免费和 VIP 都可使用。
- 不作为高成本能力扣减，只记录搜索次数或普通素材次数。

### 6.6 GIPHY 表情包策略

适用场景：

- 轻松、娱乐、社交传播类文章。
- 文章中少量情绪增强。

设计注意：

- GIPHY 不应和普通图片 provider 混在同一个搜索网格中。
- 前端需要单独展示 Powered by GIPHY 等归因要求。
- 不建议长期缓存或二次分发不符合条款的 GIF。

首版策略：

- 作为单独的表情包面板。
- 默认不自动插入正文，由用户手动选择。

### 6.7 SVG 概念示意图策略

适用场景：

- 抽象概念解释。
- 简单框图。
- 对比图。
- 模型示意图。

实现方式：

- AI 输出受控 JSON 结构。
- 后端模板渲染 SVG。
- 不允许模型直接输出无限制 SVG。

安全要求：

- 移除 `script`、`foreignObject`、事件属性和外部链接。
- 限制 SVG 尺寸、节点数量和文本长度。
- 统一使用安全模板和白名单属性。

### 6.8 Nano Banana AI 生图策略

适用场景：

- 高级封面图。
- 概念视觉。
- 风格化配图。
- 图库无法满足的原创视觉。

权限建议：

- 免费用户不可用或仅提供极少试用。
- Pro 用户有少量月度额度。
- Premium 用户拥有更高额度和更高优先级。

成本控制：

- 生图前先做权限和额度校验。
- 生图 prompt 需要保存。
- 失败不扣费或进入补偿逻辑。
- 对重复 prompt 可以做短期缓存。

## 7. 会员与配额设计

### 7.1 会员档位

建议首版设计三档：

| 档位 | 定位 | 能力 |
| --- | --- | --- |
| Free | 体验用户 | 少量文章额度、基础图库、Mermaid、Iconify、基础导出。 |
| Pro | 个人创作者 | 更多文章额度、更多图库搜索、SVG 概念图、少量 AI 生图、HTML/素材包导出。 |
| Premium | 高频创作者 | 高额度、Nano Banana 更高额度、优先队列、高级配图策略、更多历史版本。 |

### 7.2 Stripe 集成方式

Stripe 负责真实支付和订阅生命周期，系统内部保存会员快照。

核心组件：

- Stripe Product：对应 Free、Pro、Premium 产品能力。
- Stripe Price：对应月付或年付价格。
- Stripe Checkout：创建订阅支付页面。
- Stripe Customer Portal：用户管理支付方式、取消订阅、查看账单。
- Stripe Webhook：同步订阅状态。
- Stripe Entitlements：同步功能权限。

### 7.3 Webhook 事件

首版重点处理：

| 事件 | 处理 |
| --- | --- |
| `checkout.session.completed` | 创建或绑定 Stripe customer，初始化订阅信息。 |
| `customer.subscription.created` | 创建内部会员订阅快照。 |
| `customer.subscription.updated` | 更新计划、状态、周期时间。 |
| `customer.subscription.deleted` | 降级或取消会员权益。 |
| `invoice.paid` | 刷新周期配额。 |
| `invoice.payment_failed` | 标记付款异常，提示用户更新支付方式。 |
| `entitlements.active_entitlement_summary.updated` | 同步功能权限开关。 |

Webhook 必须实现幂等：

- 保存 Stripe event id。
- 同一个 event id 只处理一次。
- 处理失败可重试。
- 所有会员状态变更写审计日志。

### 7.4 配额类型

首版建议配额包括：

- 每月文章生成次数。
- 每月 AI 生图次数。
- 每月图库搜索次数。
- 每月高级导出次数。
- 单篇文章最大字数。
- 单篇文章最大配图数。

每次扣减写 `quota_transactions`，包含：

- 用户 ID。
- 订阅 ID。
- 配额类型。
- 扣减数量。
- 关联任务 ID。
- 扣减原因。
- 扣减前余额。
- 扣减后余额。
- 是否可回滚。

### 7.5 权限控制

权限检查发生在以下位置：

- 创建文章任务前。
- 选择高级模型前。
- 执行 AI 生图前。
- 搜索高成本图库前。
- 导出高级格式前。
- 后台访问前。

权限不足时返回标准错误：

```json
{
  "code": "quota_insufficient",
  "detail": "当前会员额度不足，请升级会员或等待下个计费周期。",
  "required_plan": "Pro",
  "quota_type": "ai_image_generation"
}
```

## 8. 数据模型建议

### 8.1 用户与账号

`users`

| 字段 | 说明 |
| --- | --- |
| `id` | 用户 ID。 |
| `email` | 邮箱。 |
| `password_hash` | 密码哈希。 |
| `display_name` | 显示名称。 |
| `role` | `user` 或 `admin`。 |
| `status` | 正常、禁用、删除。 |
| `created_at` | 创建时间。 |
| `updated_at` | 更新时间。 |

### 8.2 文章

`articles`

| 字段 | 说明 |
| --- | --- |
| `id` | 文章 ID。 |
| `user_id` | 所属用户。 |
| `title` | 当前标题。 |
| `topic` | 初始选题。 |
| `status` | 草稿、生成中、完成、归档。 |
| `current_version_id` | 当前版本。 |
| `created_at` | 创建时间。 |
| `updated_at` | 更新时间。 |

`article_versions`

| 字段 | 说明 |
| --- | --- |
| `id` | 版本 ID。 |
| `article_id` | 文章 ID。 |
| `version_no` | 版本号。 |
| `title` | 标题。 |
| `outline_json` | 大纲 JSON。 |
| `content_json` | Tiptap JSON。 |
| `content_markdown` | Markdown 快照。 |
| `status` | 草稿、已完成、导出中。 |
| `created_by` | 创建者或系统。 |
| `created_at` | 创建时间。 |

### 8.3 创作任务

`article_runs`

| 字段 | 说明 |
| --- | --- |
| `id` | 运行任务 ID。 |
| `article_id` | 文章 ID。 |
| `user_id` | 用户 ID。 |
| `status` | 当前状态。 |
| `input_json` | 用户输入和创作参数。 |
| `state_json` | LangGraph 状态快照。 |
| `selected_title` | 用户确认标题。 |
| `approved_outline_json` | 用户确认大纲。 |
| `error_code` | 失败代码。 |
| `error_message` | 失败信息。 |
| `started_at` | 开始时间。 |
| `completed_at` | 完成时间。 |
| `created_at` | 创建时间。 |
| `updated_at` | 更新时间。 |

### 8.4 素材

`assets`

| 字段 | 说明 |
| --- | --- |
| `id` | 素材 ID。 |
| `user_id` | 所属用户。 |
| `article_id` | 所属文章。 |
| `run_id` | 来源任务。 |
| `provider` | `pexels`、`mermaid`、`iconify`、`giphy`、`svg`、`nano_banana`。 |
| `asset_type` | 图片、图标、图表、GIF、SVG。 |
| `title` | 素材标题。 |
| `prompt` | 生成提示词或搜索词。 |
| `source_url` | 原始来源链接。 |
| `author_name` | 作者名称。 |
| `author_url` | 作者链接。 |
| `storage_url` | 持久化 URL。 |
| `metadata_json` | 尺寸、授权、颜色、标签等。 |
| `created_at` | 创建时间。 |

### 8.5 会员与配额

`subscriptions`

| 字段 | 说明 |
| --- | --- |
| `id` | 内部订阅 ID。 |
| `user_id` | 用户 ID。 |
| `stripe_customer_id` | Stripe customer ID。 |
| `stripe_subscription_id` | Stripe subscription ID。 |
| `plan` | Free、Pro、Premium。 |
| `status` | active、past_due、cancelled、trialing。 |
| `current_period_start` | 当前周期开始时间。 |
| `current_period_end` | 当前周期结束时间。 |
| `created_at` | 创建时间。 |
| `updated_at` | 更新时间。 |

`user_entitlements`

| 字段 | 说明 |
| --- | --- |
| `id` | 权限 ID。 |
| `user_id` | 用户 ID。 |
| `lookup_key` | Stripe Entitlement 或内部权限 key。 |
| `enabled` | 是否启用。 |
| `source` | stripe 或 internal。 |
| `updated_at` | 更新时间。 |

`quota_balances`

| 字段 | 说明 |
| --- | --- |
| `id` | 余额 ID。 |
| `user_id` | 用户 ID。 |
| `quota_type` | 配额类型。 |
| `period` | 周期，例如 2026-05。 |
| `limit_value` | 周期限额。 |
| `used_value` | 已用额度。 |
| `remaining_value` | 剩余额度。 |
| `updated_at` | 更新时间。 |

`quota_transactions`

| 字段 | 说明 |
| --- | --- |
| `id` | 流水 ID。 |
| `user_id` | 用户 ID。 |
| `quota_type` | 配额类型。 |
| `amount` | 扣减或返还数量。 |
| `run_id` | 关联任务。 |
| `reason` | 扣减原因。 |
| `idempotency_key` | 幂等 key。 |
| `created_at` | 创建时间。 |

### 8.6 智能体执行日志

`agent_execution_logs`

| 字段 | 说明 |
| --- | --- |
| `id` | 日志 ID。 |
| `run_id` | 创作任务 ID。 |
| `user_id` | 用户 ID。 |
| `agent_name` | 智能体名称。 |
| `node_name` | LangGraph 节点名称。 |
| `status` | started、succeeded、failed、retried。 |
| `input_summary` | 输入摘要。 |
| `output_summary` | 输出摘要。 |
| `model` | 使用模型。 |
| `prompt_tokens` | 输入 token。 |
| `completion_tokens` | 输出 token。 |
| `cost_usd` | 预估成本。 |
| `duration_ms` | 执行耗时。 |
| `error_code` | 错误代码。 |
| `error_message` | 错误信息。 |
| `created_at` | 创建时间。 |

## 9. API 设计

### 9.1 创作任务 API

`POST /api/articles/runs`

创建新的文章创作任务。

请求体：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "audience": "中文自媒体读者",
  "tone": "专业但易懂",
  "target_platform": "wechat_longform",
  "expected_length": 3000,
  "visual_preference": ["pexels", "mermaid", "nano_banana"]
}
```

响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "created",
  "events_url": "/api/articles/runs/run_123/events"
}
```

`GET /api/articles/runs/{run_id}`

获取任务详情和当前状态。

`POST /api/articles/runs/{run_id}/cancel`

取消正在执行的任务。

### 9.2 SSE API

`GET /api/articles/runs/{run_id}/events`

订阅创作任务事件流。

要求：

- 使用 `text/event-stream`。
- 支持事件 ID。
- 支持断线后根据 last event id 回放。
- 任务完成后发送 `run.completed` 并关闭连接。

### 9.3 HITL API

`POST /api/articles/runs/{run_id}/resume-title`

提交标题确认结果。

请求体：

```json
{
  "selected_title": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
  "source_candidate_id": "title_3",
  "user_edited": true,
  "feedback": "希望更强调行动价值"
}
```

`POST /api/articles/runs/{run_id}/resume-outline`

提交大纲确认结果。

请求体：

```json
{
  "outline": [
    {
      "title": "为什么传统知识管理正在失效",
      "goal": "引出痛点",
      "expected_words": 600
    }
  ],
  "feedback": "增加一个关于实践工具的章节"
}
```

### 9.4 编辑与重写 API

`POST /api/articles/{article_id}/rewrite`

对选中内容执行局部重写。

`POST /api/articles/{article_id}/versions`

保存新的文章版本。

`GET /api/articles/{article_id}/versions`

查看版本列表。

### 9.5 素材 API

`POST /api/assets/search`

搜索图库、图标或表情包。

`POST /api/assets/generate`

生成 Mermaid、SVG 或 Nano Banana 图片。

`POST /api/assets/{asset_id}/attach`

将素材插入到文章指定位置。

### 9.6 会员 API

`GET /api/me/entitlements`

获取当前用户权限和额度。

`POST /api/billing/checkout-session`

创建 Stripe Checkout session。

`POST /api/billing/portal-session`

创建 Stripe Customer Portal session。

`POST /api/billing/webhook/stripe`

接收 Stripe webhook。

### 9.7 后台 API

`GET /api/admin/users`

查看用户列表。

`GET /api/admin/subscriptions`

查看订阅列表。

`GET /api/admin/runs`

查看创作任务列表。

`GET /api/admin/agent-metrics`

查看智能体耗时、成功率、失败率和成本统计。

## 10. 实时事件设计

### 10.1 事件格式

统一事件格式：

```json
{
  "id": "evt_123",
  "run_id": "run_123",
  "event": "agent.started",
  "sequence": 12,
  "created_at": "2026-05-18T22:00:00Z",
  "data": {}
}
```

### 10.2 事件类型

| 事件 | 说明 |
| --- | --- |
| `run.created` | 创作任务已创建。 |
| `run.started` | 工作流开始执行。 |
| `agent.started` | 某个智能体开始执行。 |
| `agent.progress` | 智能体阶段性进度。 |
| `token.delta` | 文本增量输出。 |
| `title.candidate` | 输出一个候选标题。 |
| `outline.delta` | 大纲增量输出。 |
| `hitl.required` | 等待用户输入。 |
| `hitl.resumed` | 用户已提交确认结果。 |
| `asset.planned` | 配图计划已生成。 |
| `asset.searching` | 正在搜索素材。 |
| `asset.ready` | 素材已可用。 |
| `quota.consumed` | 配额已扣减。 |
| `agent.failed` | 智能体节点失败。 |
| `agent.retried` | 智能体节点重试。 |
| `run.completed` | 创作任务完成。 |
| `run.failed` | 创作任务失败。 |

### 10.3 事件存储

事件需要同时满足实时推送和断线恢复：

- Redis Stream 保存近期事件，用于 SSE 实时推送和短期回放。
- MySQL 保存关键事件和最终状态，用于审计和后台查看。
- 事件包含递增 `sequence`，前端据此去重和排序。

## 11. 可观测性设计

### 11.1 AOP 装饰器

为智能体节点提供统一装饰器：

```python
@observe_agent(agent_name="title_agent", node_name="generate_titles")
async def generate_titles(state):
    ...
```

装饰器负责：

- 记录开始时间和结束时间。
- 捕获异常。
- 记录模型名称。
- 记录 token 和成本。
- 记录输入摘要和输出摘要。
- 写入 `agent_execution_logs`。
- 发出 `agent.started`、`agent.failed`、`agent.retried` 等事件。

### 11.2 指标统计

后台需要统计：

- 总任务数。
- 成功任务数。
- 失败任务数。
- 平均创作耗时。
- 各智能体平均耗时。
- 各智能体失败率。
- 用户活跃度。
- 文章生成量。
- AI 生图使用量。
- token 消耗和预估成本。
- provider 错误分布。

### 11.3 OpenTelemetry

OpenTelemetry 用于服务级观测：

- FastAPI 请求耗时。
- HTTP 状态码分布。
- 外部 API 调用耗时。
- worker 任务耗时。
- 数据库查询耗时。

首版可以先输出到日志或轻量 collector，后续再接 Grafana、Tempo、Jaeger 或云厂商 APM。

### 11.4 LangSmith 可选

LangSmith 不作为默认必需依赖，原因是用户内容可能进入第三方 SaaS。建议设计为可选开关：

- 开发环境可开启。
- 生产环境默认关闭。
- 需要明确隐私策略和脱敏策略后再开放。

## 12. 前端设计

### 12.1 页面结构

首版页面：

- 登录/注册页。
- 文章库。
- 新建创作页。
- 创作工作台。
- 文章编辑页。
- 会员中心。
- 账户设置。
- 基础管理后台。

### 12.2 创作工作台

工作台核心区域：

- 左侧：创作步骤和智能体执行过程。
- 中间：标题候选、大纲编辑、正文编辑器。
- 右侧：配图策略、素材候选、会员额度提示。
- 底部：实时事件状态、错误提示、导出操作。

### 12.3 编辑器

Tiptap 编辑器需要支持：

- 标题。
- 段落。
- 二级和三级标题。
- 引用。
- 有序和无序列表。
- 图片。
- Mermaid 图。
- SVG 图。
- 图标块。
- 选中文本局部重写。
- 保存版本。

内部以 Tiptap JSON 为主，导出时转换为 Markdown 或 HTML。

## 13. 部署方案

### 13.1 Docker 服务拆分

首版建议服务：

- `frontend`：Vue3/Vite 构建产物，由 Nginx 提供静态服务。
- `api`：FastAPI API 服务。
- `worker`：arq worker，执行 LangGraph 工作流和外部 API 调用。
- `mysql`：MySQL 8。
- `redis`：Redis。
- `nginx`：反向代理、HTTPS、静态资源。

对象存储使用外部 S3 兼容服务，不建议直接把用户素材长期放在应用容器磁盘。

### 13.2 环境变量

关键环境变量：

```bash
DATABASE_URL=
REDIS_URL=
OPENAI_API_KEY=
GEMINI_API_KEY=
PEXELS_API_KEY=
GIPHY_API_KEY=
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_PRICE_PRO_MONTHLY=
STRIPE_PRICE_PREMIUM_MONTHLY=
S3_ENDPOINT=
S3_ACCESS_KEY_ID=
S3_SECRET_ACCESS_KEY=
S3_BUCKET=
S3_PUBLIC_BASE_URL=
ENABLE_LANGSMITH=false
LANGSMITH_API_KEY=
```

### 13.3 部署原则

- API 和 worker 使用同一份代码镜像，不同启动命令。
- worker 可以横向扩容。
- Redis 和 MySQL 生产环境建议使用托管服务或独立持久盘。
- 所有 webhook 需要 HTTPS。
- Stripe webhook endpoint 需要严格校验签名。
- 生成素材上传对象存储后，数据库只保存 URL 和元数据。

## 14. 测试与验收

### 14.1 后端测试

需要覆盖：

- 用户注册登录。
- 文章任务创建。
- 额度检查。
- LangGraph 中断和恢复。
- SSE 事件输出。
- 素材策略选择。
- Stripe webhook 幂等。
- 配额扣减和回滚。
- 智能体日志记录。

### 14.2 前端测试

需要覆盖：

- 创建创作任务。
- 接收 SSE 事件。
- 标题选择和编辑。
- 大纲编辑和提交。
- Tiptap 正文展示和编辑。
- 素材插入。
- 局部重写。
- 导出 Markdown、HTML 和素材包。
- 会员额度展示。

### 14.3 端到端验收

端到端验收场景：

1. 免费用户注册登录。
2. 输入一个中文选题。
3. 创建文章任务。
4. 实时看到智能体执行过程。
5. 选择一个标题。
6. 编辑并确认大纲。
7. 等待正文和配图生成完成。
8. 对一段正文执行局部重写。
9. 替换一张配图。
10. 导出 Markdown 和 HTML。
11. 检查配额已正确扣减。
12. 管理后台可以看到该任务的耗时、状态和智能体日志。

### 14.4 验收标准

功能完成需要满足：

- 核心链路可用。
- 流式事件稳定。
- 两个 HITL 节点可中断和恢复。
- 会员权限和配额能正确拦截。
- 失败时有明确错误提示和后台日志。
- 用户可以拿到可发布的图文长文成品。

## 15. 风险与应对

### 15.1 外部 API 可用性风险

风险：

- OpenAI、Gemini、Pexels、GIPHY 等服务可能限流、失败或区域不可用。

应对：

- Provider 层统一超时和重试。
- 策略层支持 fallback。
- 关键失败写入可观测日志。
- 用户侧展示可理解错误。

### 15.2 素材授权风险

风险：

- 图库和 GIF provider 有归因、缓存、展示和再分发限制。

应对：

- 保存来源和作者信息。
- 前端展示必要归因。
- 不把第三方素材包装成平台自有素材。
- GIPHY 单独面板展示，不与普通图库混排。

### 15.3 成本失控风险

风险：

- 大模型和 AI 生图成本可能过高。

应对：

- 创建任务前检查额度。
- 高成本节点执行前二次确认权限和余额。
- 记录 token 和生图成本。
- 为不同会员设置不同模型和额度。
- 对失败和重试设置预算上限。

### 15.4 长任务恢复风险

风险：

- 创作任务可能因 worker 重启、网络断开或 provider 失败中断。

应对：

- LangGraph 状态持久化。
- Redis Stream 保存事件。
- MySQL 保存任务状态和关键快照。
- worker 启动后可恢复未完成任务。

### 15.5 支付同步风险

风险：

- Stripe webhook 可能重复发送、乱序或延迟。

应对：

- webhook 幂等处理。
- 保存 Stripe event id。
- 订阅状态以 Stripe 最新查询结果为准。
- 后台提供手动同步能力。

### 15.6 内容安全风险

风险：

- 用户可能生成违规内容、敏感内容或侵权内容。

应对：

- 输入侧做基础内容检查。
- 输出侧可选接入内容安全审核。
- 对敏感类型增加拒绝或降级策略。
- 保存审计日志。

## 16. 后续路线图

### 16.1 第二阶段

- 平台适配模板，例如公众号、小红书、博客、LinkedIn。
- 更多文章类型模板。
- 更细粒度的局部编辑能力。
- 用户自定义写作风格。
- 素材收藏夹。
- 封面图专用编辑器。

### 16.2 第三阶段

- 团队空间。
- 多人协作。
- 评论和审批。
- 团队订阅和席位管理。
- 品牌资产库。
- 企业素材规范。

### 16.3 第四阶段

- 批量内容生产。
- 多平台发布适配。
- 内容日历。
- SEO 分析。
- A/B 标题测试。
- 高级 BI 报表。

## 17. 后续迭代记录

后续每次重要设计调整都应追加记录：

| 日期 | 版本 | 调整内容 | 决策原因 | 影响范围 |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |

## 18. 参考资料

- LangGraph Overview: https://docs.langchain.com/oss/python/langgraph/overview
- LangGraph Interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- FastAPI StreamingResponse: https://fastapi.tiangolo.com/advanced/custom-response/#streamingresponse
- Stripe subscription webhooks: https://docs.stripe.com/billing/subscriptions/webhooks
- Stripe Entitlements: https://docs.stripe.com/billing/entitlements
- Pexels API: https://www.pexels.com/api/documentation/
- Iconify API: https://iconify.design/docs/api/search.html
- Mermaid docs: https://mermaid.js.org/intro/
- Gemini image generation: https://ai.google.dev/gemini-api/docs/image-generation
- GIPHY API: https://developers.giphy.com/docs/api/
- OpenTelemetry FastAPI instrumentation: https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/fastapi/fastapi.html
