# AI 图文创作平台

面向中文自媒体创作者的 AI 图文创作平台。用户输入一个选题后，系统会通过多智能体协作生成标题、大纲、正文和配图，并在关键节点保留人工确认、AI 编辑、素材替换、会员额度和后台观测能力。

本仓库是一个前后端分离项目：

- 后端：FastAPI + Pydantic v2 + SQLAlchemy 2.x + Alembic + Redis/arq。
- 前端：Vue 3 + Vite + TypeScript + Pinia + Vue Router + Element Plus + Tiptap。
- 数据：MySQL 8 作为业务事实源，Redis 用于异步队列和统计缓存，本地或腾讯云 COS 保存生成素材。
- AI：DeepSeek OpenAI 兼容文本生成，OpenAI Images、Gemini Nano Banana、Pexels、Unsplash、Pixabay、Openverse、Mermaid、Iconify、GIPHY、Imgflip、Bing 图片搜索和 SVG fallback 等多来源配图能力。
- 商业化：Stripe Checkout、Customer Portal、Webhook、VIP 会员权益、额度扣减和管理员补偿。

## 目录

- [项目总览](#项目总览)
- [背景、目标与价值](#背景目标与价值)
- [核心能力](#核心能力)
- [技术栈](#技术栈)
- [总体架构](#总体架构)
- [架构分层设计](#架构分层设计)
- [核心业务工作流](#核心业务工作流)
- [数据流与事件流](#数据流与事件流)
- [开发工作流](#开发工作流)
- [目录结构与模块职责](#目录结构与模块职责)
- [快速开始](#快速开始)
- [配置说明](#配置说明)
- [运行方式](#运行方式)
- [测试与质量检查](#测试与质量检查)
- [部署说明](#部署说明)
- [接口与文档索引](#接口与文档索引)
- [贡献指南](#贡献指南)
- [分支、提交、PR 与发布流程](#分支提交pr-与发布流程)
- [常见问题 FAQ](#常见问题-faq)

## 项目总览

AI 图文创作平台解决的是“从一个选题到一篇可发布图文稿”的完整链路问题。它不是单次大模型调用 demo，而是围绕真实内容生产流程设计的创作系统。

一个典型用户路径如下：

1. 用户注册并登录。
2. 在首页输入文章选题。
3. 进入创作工作台，选择文章风格和配图偏好。
4. 后端创建创作任务，扣减文章生成额度。
5. 标题 Agent 生成候选标题，用户选择或编辑标题。
6. 大纲 Agent 生成结构化大纲，用户确认或调整大纲。
7. 正文 Agent 按大纲流式生成正文。
8. 配图分析 Agent 解析正文段落，规划每个素材槽位。
9. 配图生成 Agent 调用多来源图片 provider，经过质量门后落库。
10. 系统将正文和素材合成为文章版本。
11. 用户在完成态工作台中编辑、复制、导出 Markdown、下载素材包，或使用 AI 编辑助手优化局部段落。

平台当前重点服务单篇图文长文创作，适合公众号、博客、知识型文章、观点型文章和营销型长文等场景。

## 背景、目标与价值

### 背景

中文内容创作者常见痛点包括：

- 有选题但难以快速展开为稳定结构。
- 标题、大纲、正文、配图之间经常脱节。
- AI 一次性生成的长文质量不稳定，且过程不可观察。
- 配图来源、版权、图文相关性和素材管理成本高。
- 免费和付费用户的能力边界、额度、成本统计难以落地。
- 多智能体执行链路难排查，失败原因很难复盘。

本项目把“生成一篇文章”拆解为可观察、可暂停、可恢复、可计费、可审计的工作流，让 AI 不只是输出文本，而是参与完整内容生产。

### 目标

- 让新人输入一个选题后，可以理解系统如何生成文章和配图。
- 让创作过程从黑盒变成有事件、有状态、有日志的透明流水线。
- 让关键创作决策保留人工确认，例如标题、大纲和配图方案。
- 让素材生成具备多来源 fallback、版权 metadata、质量门和本地可验证模式。
- 让会员权益和额度成为后端最终校验边界，而不是只由前端控制。
- 让管理后台可以观察用户、额度、订单、智能体耗时、失败率和审计记录。

### 价值

- 对创作者：缩短从选题到成稿的时间，并保留对标题、大纲、配图和最终稿的控制权。
- 对产品：将 AI 生成能力产品化为可计费、可观测、可恢复的创作流程。
- 对研发：模块边界清晰，Agent、素材 provider、会员策略和前端页面可以独立演进。
- 对运营：通过 Stripe 和后台管理沉淀订阅、权益、用量和失败数据。

## 核心能力

| 能力 | 当前实现 |
| --- | --- |
| 用户系统 | 注册、登录、退出、Session Cookie、CSRF、账户设置、密码修改、登录设备管理。 |
| 文章创作 | 创建创作任务、标题候选、大纲确认、正文生成、配图计划、素材生成、文章版本落库。 |
| Human-in-the-loop | 支持 `hitl_mode=required`，标题和大纲默认人工确认；可开启配图方案人工审阅。 |
| 自动闭环 | 支持 `hitl_mode=auto`，用于自动选择标题、确认大纲并完成文章生成。 |
| SSE 实时事件 | `GET /api/articles/runs/{run_id}/events?follow=true` 推送智能体、正文 token、素材和终态事件。 |
| 文章库 | 列表、详情、版本、素材、归档软删除、当前版本读取。 |
| 编辑能力 | 完成态工作台展示最终 Markdown，支持复制富文本、导出 Markdown、下载素材包、AI 编辑建议应用为新版本。 |
| 素材调整 | 支持换图、重新生成、移动、移除，并可生成新的文章版本。 |
| 多来源配图 | Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、本地表情包、Imgflip、GIPHY、Bing、SVG fallback。 |
| 素材存储 | 本地 `/generated-assets` 静态目录和腾讯云 COS。 |
| 会员体系 | 免费和 VIP 权益、文章额度、图库搜索额度、AI 生图权限、并发任务限制、管理员补偿。 |
| Stripe 支付 | Checkout Session、Customer Portal、Webhook、订单记录、支付履约状态。 |
| 管理后台 | 用户列表、用户启停、额度调整、会员赠送/撤销、审计日志、会员用量、智能体指标。 |
| 可观测性 | `article_run_events`、`agent_execution_logs`、Agent metrics、结构化失败原因。 |

## 技术栈

### 后端

| 分类 | 技术 | 用途 |
| --- | --- | --- |
| Web 框架 | FastAPI | REST API、SSE、Stripe webhook、自动 OpenAPI 文档。 |
| 数据模型 | Pydantic v2 | 请求响应校验、配置校验、AI 结构化输出。 |
| ORM | SQLAlchemy 2.x Async | 异步 MySQL 访问、事务边界。 |
| 迁移 | Alembic | 数据库 schema 版本管理。 |
| 数据库 | MySQL 8 | 用户、文章、版本、任务、事件、素材、会员、订单和日志。 |
| 队列 | Redis + arq | 异步文章生成任务和 worker。 |
| AI SDK | OpenAI Python SDK | DeepSeek OpenAI 兼容文本生成、OpenAI Images。 |
| 图片处理 | Pillow | 图片 payload、格式和衍生处理。 |
| 支付 | Stripe Python SDK | Checkout、Customer Portal、Webhook 和支付记录。 |
| 对象存储 | cos-python-sdk-v5 | 腾讯云 COS 素材上传。 |
| 测试 | pytest + pytest-asyncio + aiosqlite | 后端异步单元和集成测试。 |
| 静态检查 | Ruff | import、语法、常见 bug 检查。 |

### 前端

| 分类 | 技术 | 用途 |
| --- | --- | --- |
| UI 框架 | Vue 3 | 单页应用和组件化页面。 |
| 构建 | Vite | 本地开发、代理、生产构建。 |
| 类型 | TypeScript | API 类型、Store 类型、组件类型。 |
| 路由 | Vue Router | 首页、工作台、文章库、会员中心、后台。 |
| 状态 | Pinia | 登录态、创作任务、SSE 状态。 |
| UI 组件 | Element Plus | 表单、表格、按钮、弹窗、通知。 |
| 编辑器 | Tiptap | 正文编辑器骨架和后续富文本能力。 |
| 图标 | Element Plus Icons、Iconify | 导航、按钮和素材来源图标。 |
| 图表渲染 | Mermaid | 文章内图表素材和 README 架构图。 |
| 测试 | Vitest + jsdom + Vue Test Utils | 前端单元和组件测试。 |

## 总体架构

```mermaid
flowchart TB
    User["用户浏览器"]
    FE["Vue 3 SPA<br/>首页 / 创作工作台 / 文章库 / 会员中心 / 管理后台"]
    API["FastAPI API<br/>认证 / 文章 / 创作任务 / 素材 / 支付 / 后台"]
    SSE["SSE 事件流<br/>历史回放 + follow 实时订阅"]
    Worker["arq Worker 或本地 BackgroundTasks"]
    Orchestrator["ArticleCreationOrchestrator<br/>创作阶段编排"]
    Agents["5 个主智能体<br/>Title / Outline / Body / Asset Analysis / Asset Generation"]
    AIClient["AIClient<br/>DeepSeek OpenAI 兼容 / OpenAI SDK"]
    ImageProviders["图片与视觉 Provider<br/>图库 / 生图 / 图表 / 图标 / 表情包 / SVG"]
    MySQL[("MySQL 8<br/>业务事实源")]
    Redis[("Redis<br/>队列 / 缓存 / 指标")]
    Storage["素材存储<br/>本地 generated-assets / 腾讯云 COS"]
    Stripe["Stripe<br/>Checkout / Portal / Webhook"]

    User --> FE
    FE -->|"Cookie Session + CSRF"| API
    FE -->|"EventSource"| SSE
    API --> MySQL
    API --> Redis
    API --> Stripe
    API -->|"创建任务 / HITL 恢复"| Worker
    Worker --> Orchestrator
    Orchestrator --> Agents
    Agents --> AIClient
    Agents --> ImageProviders
    ImageProviders --> Storage
    ImageProviders --> MySQL
    Orchestrator --> MySQL
    Orchestrator --> Redis
    Orchestrator --> SSE
    SSE --> MySQL
    SSE --> Redis
```

### 关键事实源

- MySQL 是任务状态、文章内容、文章版本、素材、订单、会员、额度、事件和智能体日志的最终事实源。
- SSE 只负责实时展示，不作为唯一持久化来源。
- Redis 在当前实现中承担 arq 队列、管理端指标缓存等职责，事件 follow 当前以短会话轮询 MySQL 为主。
- 本地开发可以使用 `ARTICLE_GENERATION_DISPATCH_MODE=local`，不必单独启动 worker。
- 正式异步队列建议使用 `ARTICLE_GENERATION_DISPATCH_MODE=arq` 并启动 `arq app.workers.arq_worker.WorkerSettings`。

## 架构分层设计

```mermaid
flowchart TB
    subgraph L1["表现层"]
        Home["HomeView<br/>选题入口"]
        Workspace["WorkspaceView<br/>创建态 / 生成态 / 完成态编辑"]
        Library["ArticleLibraryView<br/>文章库"]
        BillingFE["BillingView<br/>会员中心"]
        AdminFE["AdminView<br/>管理后台"]
    end

    subgraph L2["前端应用层"]
        Router["Vue Router<br/>权限守卫"]
        Stores["Pinia Stores<br/>auth / articleRuns"]
        ApiClient["API Clients<br/>auth / articles / articleRuns / billing / admin"]
        Components["业务组件<br/>AgentTimeline / ArticleEditorPane / AssetStrategyPanel"]
    end

    subgraph L3["API 接入层"]
        Routes["FastAPI Routes<br/>auth / articles / article-runs / assets / billing / admin"]
        Deps["依赖注入<br/>Session / CurrentUser / CSRF / Admin"]
        Schemas["Pydantic Schemas<br/>请求响应类型"]
        Errors["AppError<br/>统一错误响应"]
    end

    subgraph L4["领域服务层"]
        AuthSvc["AuthService"]
        ArticleRunSvc["ArticleRunService"]
        ArticleSvc["ArticleService"]
        AssetRevisionSvc["AssetRevisionService"]
        BillingSvc["BillingService"]
        MembershipSvc["MembershipPolicyService"]
        AdminSvc["AdminUserService"]
    end

    subgraph L5["创作编排层"]
        Runner["ArticleCreationRunner<br/>兼容外壳"]
        Orchestrator2["ArticleCreationOrchestrator<br/>状态流转 / HITL / 失败收束"]
        EventCtx["RunEventPublisher / RunEventStreamService"]
        AgentRegistry["ArticleAgentRegistry"]
    end

    subgraph L6["AI 与素材能力层"]
        TitleAgent["TitleAgent"]
        OutlineAgent["OutlineAgent"]
        BodyAgent["BodyAgent"]
        AssetAnalysisAgent["AssetAnalysisAgent"]
        AssetGenerationAgent["AssetGenerationAgent"]
        Editorial["Editorial Quality Gates<br/>标题 / 大纲 / 正文 / 事实 / 视觉"]
        VisualOrch["VisualAssetOrchestrator"]
        Providers["Image Providers<br/>Pexels / Unsplash / Pixabay / Openverse / Mermaid / Iconify / AI Images / Meme / SVG"]
    end

    subgraph L7["基础设施层"]
        Models["SQLAlchemy Models"]
        DB[("MySQL")]
        Queue[("Redis / arq")]
        Files["generated-assets / Tencent COS"]
        Payments["Stripe"]
    end

    L1 --> L2
    L2 --> L3
    L3 --> L4
    L4 --> L5
    L5 --> L6
    L4 --> L7
    L5 --> L7
    L6 --> L7
```

### 分层职责

| 层级 | 职责 | 代表模块 |
| --- | --- | --- |
| 表现层 | 页面布局、用户操作、创作状态展示、编辑和后台视图。 | `frontend/src/views/`、`frontend/src/components/` |
| 前端应用层 | 路由权限、登录态、API 客户端、SSE 连接、前端类型。 | `frontend/src/router/`、`frontend/src/stores/`、`frontend/src/api/` |
| API 接入层 | 认证、CSRF、请求校验、响应模型、错误标准化。 | `backend/app/api/`、`backend/app/schemas/`、`backend/app/core/errors.py` |
| 领域服务层 | 用户、文章、任务、会员、账单、素材修订和后台业务规则。 | `backend/app/services/` |
| 创作编排层 | 任务状态机、Agent 顺序、HITL 暂停恢复、事件发布、最终版本创建。 | `backend/app/workflows/article_creation/` |
| AI 与素材能力层 | 大模型调用、结构化输出、质量门、图片 provider、存储和 fallback。 | `backend/app/ai/`、`backend/app/services/images/`、`backend/app/services/editorial/` |
| 基础设施层 | 数据库、队列、静态素材、对象存储、支付 webhook、迁移。 | `backend/app/models/`、`backend/migrations/`、Redis、Stripe |

## 核心业务工作流

### 1. 用户请求到成稿的端到端流程

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant FE as Vue 工作台
    participant API as FastAPI
    participant RunSvc as ArticleRunService
    participant Worker as Worker/local task
    participant Orch as ArticleCreationOrchestrator
    participant Agent as 5 个智能体
    participant Img as VisualAssetOrchestrator
    participant DB as MySQL
    participant SSE as SSE

    User->>FE: 输入选题并提交创作设定
    FE->>API: POST /api/articles/runs
    API->>RunSvc: 校验登录态、CSRF、会员权益、额度
    RunSvc->>DB: 创建 Article、ArticleRun、quota transaction、run.created event
    RunSvc->>Worker: local 后台任务或 arq 入队
    API-->>FE: run_id、article_id、events_url
    FE->>SSE: GET events?follow=true

    Worker->>Orch: run(run_id)
    Orch->>Agent: TitleAgent
    Agent->>DB: 写 title_result、质量报告、事件
    SSE-->>FE: title.candidates.created
    Orch-->>DB: 状态 waiting_title
    FE-->>User: 展示候选标题

    User->>FE: 选择或编辑标题
    FE->>API: POST resume-title
    API->>DB: 保存 selected_title、hitl.resumed
    API->>Worker: 继续任务
    Worker->>Orch: OutlineAgent
    Orch->>DB: 写 outline_result、事件、状态 waiting_outline
    SSE-->>FE: outline.created
    FE-->>User: 展示大纲确认

    User->>FE: 确认大纲
    FE->>API: POST resume-outline
    API->>DB: 保存 approved_outline
    API->>Worker: 继续任务
    Worker->>Orch: BodyAgent
    Agent->>SSE: body.section.started / body.delta / body.completed
    Orch->>Agent: AssetAnalysisAgent
    Agent->>DB: 写 asset.plan.created

    alt 开启配图方案审阅
        Orch->>DB: 状态 waiting_asset_plan
        SSE-->>FE: asset.plan.review_required
        User->>FE: 修改或确认配图方案
        FE->>API: POST resume-asset-plan
    end

    Orch->>Img: AssetGenerationAgent 生成素材
    Img->>DB: Asset 落库、事件落库
    Img->>DB: 存储 metadata、provider、license、quality gate
    Orch->>DB: 合成 Markdown、创建 ArticleVersion、标记 completed
    SSE-->>FE: run.completed
    FE-->>User: 展示完成稿、编辑和导出入口
```

### 2. 创作任务状态机

```mermaid
stateDiagram-v2
    [*] --> created
    created --> running: worker 开始
    running --> waiting_title: hitl_mode=required
    waiting_title --> running: resume-title
    running --> generating_body: auto 或大纲确认后
    running --> waiting_outline: hitl_mode=required
    waiting_outline --> generating_body: resume-outline
    generating_body --> waiting_asset_plan: asset_plan_review=true
    waiting_asset_plan --> generating_assets: resume-asset-plan approve
    waiting_asset_plan --> completed: resume-asset-plan skip
    generating_body --> generating_assets: 自动通过配图方案
    generating_assets --> completed: 文章版本创建成功
    created --> cancelled: cancel
    running --> cancelled: cancel
    waiting_title --> cancelled: cancel
    waiting_outline --> cancelled: cancel
    waiting_asset_plan --> cancelled: cancel
    generating_body --> failed: 异常
    generating_assets --> failed: 异常
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

### 3. 5 个智能体职责

| 顺序 | 智能体 | 主要输入 | 主要输出 | 关键事件 |
| --- | --- | --- | --- | --- |
| 1 | `title_agent` | 选题、风格、平台、会员能力、编辑策略 | `TitleResult`、候选标题、推荐标题、标题质量报告 | `agent.started`、`title.candidates.created`、`agent.completed` |
| 2 | `outline_agent` | 已确认标题、创作 brief、读者旅程 | `OutlineResult`、章节结构、章节目标和字数 | `outline.created` |
| 3 | `body_agent` | 已确认大纲、标题、风格、质量约束 | `BodyResult`、分节 Markdown、流式正文 | `body.section.started`、`body.delta`、`body.completed` |
| 4 | `asset_analysis_agent` | 正文、语义段落、标题、大纲、会员权限 | `VisualAssetPlan`、槽位、段落锚点、provider 偏好 | `asset.semantic_blocks.created`、`asset.plan.created` |
| 5 | `asset_generation_agent` | 已批准配图计划、provider 策略、质量门 | `AssetPlacementResult`、素材文件、metadata、正文插图 | `asset.strategy.decided`、`asset.provider.started`、`asset.completed`、`asset.placement.completed` |

### 4. Human-in-the-loop 流程

当前实现支持三类人工参与点：

| 节点 | 默认行为 | 人工能力 | 对应接口 |
| --- | --- | --- | --- |
| 标题确认 | 前端默认创建 `hitl_mode=required`，任务停在 `waiting_title`。 | 选择候选标题、编辑标题、提交反馈。 | `POST /api/articles/runs/{run_id}/resume-title` |
| 大纲确认 | 标题确认后生成大纲，任务停在 `waiting_outline`。 | 编辑章节标题、目标、字数和反馈。 | `POST /api/articles/runs/{run_id}/resume-outline` |
| 配图方案审阅 | 仅当 `asset_plan_review=true` 时启用。 | 启用/禁用 slot、修改 provider、搜索词、alt、caption、比例，或要求 AI 重拟。 | `POST /api/articles/runs/{run_id}/resume-asset-plan`、`POST /api/articles/runs/{run_id}/asset-plan/revise` |

### 5. 编辑和素材修订流程

文章完成后，编辑能力集中在工作台完成态：

1. 前端读取文章详情、当前版本 Markdown 和当前生效素材。
2. 用户可以复制富文本、导出 Markdown、下载素材 ZIP。
3. 用户选择正文段落后创建 AI 编辑建议。
4. 后端只生成建议，不直接覆盖正文。
5. 用户接受建议后，后端创建新的 `ArticleVersion` 并更新 `current_version_id`。
6. 用户对素材执行“换一张”“重新生成”“移除”等操作时，后端创建 `asset_revisions`，并在传入 `version_id` 时同步创建新的文章版本。
7. 已被替换或移除的素材会通过 metadata 标记，不再出现在当前生效素材列表中。

## 数据流与事件流

### 数据写入路径

```mermaid
flowchart LR
    Request["创作请求"]
    Quota["会员权益与额度校验"]
    Article["articles"]
    Run["article_runs"]
    Events["article_run_events"]
    Logs["agent_execution_logs"]
    Assets["assets / asset_revisions"]
    Versions["article_versions"]
    Usage["quota_transactions / membership_usage_events"]

    Request --> Quota
    Quota --> Usage
    Quota --> Article
    Article --> Run
    Run --> Events
    Run --> Logs
    Run --> Assets
    Assets --> Versions
    Run --> Versions
```

### 主要数据模型

| 模型 | 职责 |
| --- | --- |
| `users` | 用户基础信息、角色、状态。 |
| `auth_sessions` | 登录 Session、CSRF token hash、过期时间、撤销状态。 |
| `articles` | 文章主记录、标题、状态、当前版本。 |
| `article_versions` | 每次生成或编辑后的 Markdown/结构化内容版本。 |
| `article_runs` | 单次创作任务、输入参数、状态、HITL 数据、错误信息、状态 JSON。 |
| `article_run_events` | SSE 历史事件和实时 follow 的事实来源。 |
| `assets` | 当前和历史素材记录、provider、存储 URL、版权和质量 metadata。 |
| `asset_revisions` | 素材替换、重生成、移动、移除等修订记录。 |
| `article_assistant_operations` | AI 编辑建议、应用状态和新版本关联。 |
| `subscriptions` / `user_entitlements` | 订阅、权益、VIP 状态。 |
| `quota_balances` / `quota_transactions` | 用户额度余额和扣减/补偿流水。 |
| `payment_records` / `stripe_events` | Stripe 支付订单、webhook 幂等和履约。 |
| `agent_execution_logs` | 智能体输入输出摘要、耗时、状态、错误和 prompt 摘要。 |
| `admin_audit_logs` | 管理员操作审计。 |

### SSE 事件格式

SSE 使用标准 `text/event-stream`，事件 ID 使用 `article_run_events.sequence`：

```text
id: 12
event: body.delta
data: {"run_id":"run_xxx","section_id":"section_1","delta":"..."}

```

前端通过 named event 监听，例如：

```ts
source.addEventListener('body.delta', (event) => {
  const payload = JSON.parse(event.data)
})
```

断线重连时浏览器会携带 `Last-Event-ID`，后端按 sequence 续传。任务进入 `completed`、`failed` 或 `cancelled` 后，前端会关闭 `EventSource`。

## 开发工作流

### 需求到交付流程

```mermaid
flowchart TD
    A["明确需求和验收标准"] --> B{"方案是否收敛"}
    B -->|"否"| C["写设计草案 / 调研 / 原型验证"]
    C --> D["设计状态 Draft / Review"]
    D --> E{"用户确认或方案 Approved"}
    E -->|"否"| C
    E -->|"是"| F["进入执行模式"]
    B -->|"是"| F
    F --> G{"是否 API 行为变化"}
    G -->|"是"| H["更新 docs/api/"]
    G -->|"否"| I
    H --> I["实现代码和测试"]
    I --> J{"是否用户可见功能"}
    J -->|"是"| K["更新 docs/status/"]
    J -->|"否"| L
    K --> L["运行风险匹配的验证"]
    L --> M{"验证通过"}
    M -->|"否"| N["定位问题并修复"]
    N --> I
    M -->|"是"| O["Ready for Human QA"]
```

### 项目内约定

- 默认使用简体中文沟通和编写文档。
- 后端接口变化必须同步 `docs/api/`。
- 每完成一个可独立描述的功能，必须同步 `docs/status/`。
- 涉及权限、安全、额度、敏感信息、事务、迁移时，需要补充边界测试。
- 涉及第三方库、框架、SDK、CLI 或云服务文档时，应使用 Context7 或官方文档确认当前用法。
- 默认不自动执行 `git commit`、`git push`、创建 PR、合并 PR、打 tag 或部署生产环境，除非用户明确要求。

## 目录结构与模块职责

```text
.
├── AGENTS.md
├── README.md
├── backend/
│   ├── README.md
│   ├── .env.example
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── app/
│   │   ├── main.py
│   │   ├── ai/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── workers/
│   │   └── workflows/
│   ├── migrations/
│   ├── evals/
│   └── tests/
├── frontend/
│   ├── README.md
│   ├── .env.example
│   ├── package.json
│   ├── vite.config.ts
│   ├── index.html
│   ├── public/
│   └── src/
│       ├── api/
│       ├── components/
│       ├── config/
│       ├── layouts/
│       ├── router/
│       ├── stores/
│       ├── types/
│       ├── utils/
│       └── views/
├── docs/
│   ├── api/
│   ├── design/
│   ├── plans/
│   └── status/
├── generated-assets/
├── output/
└── test-results/
```

### 根目录

| 路径 | 职责 |
| --- | --- |
| `AGENTS.md` | 项目协作规则、语言偏好、文档沉淀、Git 提交边界和完成定义。 |
| `README.md` | 项目总览、架构、工作流、运行、测试、部署和协作指南。 |
| `.gitignore` | 忽略虚拟环境、缓存、构建产物、密钥等文件。 |
| `generated-assets/` | 本地开发时生成图片、SVG、表情包等素材的默认输出目录。 |
| `output/` | 浏览器验收截图、验证摘要和临时产物。 |
| `test-results/` | 测试或浏览器工具产物目录。 |

### 后端目录

| 路径 | 职责 |
| --- | --- |
| `backend/app/main.py` | FastAPI 应用工厂，挂载 CORS、静态素材目录和 `/api` 路由。 |
| `backend/app/api/router.py` | 聚合 auth、billing、admin、articles、article-runs、assets、health 路由。 |
| `backend/app/api/routes/auth.py` | 注册、登录、退出、session、账户设置、密码修改、设备管理。 |
| `backend/app/api/routes/article_runs.py` | 创作任务创建、详情、取消、HITL 恢复、配图方案修订、SSE 事件流。 |
| `backend/app/api/routes/articles.py` | 文章列表、详情、版本、素材、素材包下载、AI 编辑建议、归档。 |
| `backend/app/api/routes/assets.py` | 素材换图、重生成、移动、移除。 |
| `backend/app/api/routes/billing.py` | 会员快照、套餐、Checkout、Customer Portal、订单、Stripe webhook。 |
| `backend/app/api/routes/admin.py` | 管理员用户、额度、会员赠送、审计、用量、智能体指标。 |
| `backend/app/core/config.py` | 环境变量、模型 key、图片 provider、存储、Stripe、Cookie、额度等配置。 |
| `backend/app/core/db.py` | SQLAlchemy 异步 engine、sessionmaker 和数据库依赖。 |
| `backend/app/core/security.py` | 密码、token、hash 等安全工具。 |
| `backend/app/core/errors.py` | `AppError` 和统一业务错误响应。 |
| `backend/app/models/` | ORM 模型，覆盖用户、认证、文章、任务、事件、素材、会员、订单、观测。 |
| `backend/app/schemas/` | API 请求响应模型和前端可参考类型来源。 |
| `backend/app/services/article_runs.py` | 创作任务创建、状态校验、配额扣减、HITL 恢复和任务派发。 |
| `backend/app/services/articles.py` | 文章列表、详情、版本、素材、归档和素材包构建。 |
| `backend/app/services/article_assistant.py` | AI 编辑建议创建、查询、应用、拒绝。 |
| `backend/app/services/asset_revisions.py` | 素材替换、重生成、移动、移除和版本应用。 |
| `backend/app/services/images/` | 多来源图片服务、provider registry、策略、质量门、并行生成、存储。 |
| `backend/app/services/editorial/` | 编辑智能层，包含质量评估、事实检查、读者旅程和视觉叙事。 |
| `backend/app/services/billing.py` | Stripe Checkout、Portal、Webhook、订单和履约。 |
| `backend/app/services/membership.py` | 免费/VIP 权益、额度、provider 权限和管理员旁路策略。 |
| `backend/app/services/run_events.py` | 创作事件写入 `article_run_events`。 |
| `backend/app/services/agent_execution_logs.py` | 智能体执行日志和管理端指标。 |
| `backend/app/ai/client.py` | DeepSeek/OpenAI 兼容 AI 客户端和本地确定性 fallback。 |
| `backend/app/ai/prompts/` | 标题、大纲、正文、配图和质量门 prompt 模板。 |
| `backend/app/workflows/article_creation/` | 创作 runner、orchestrator、事件、上下文、SSE streaming 和 agents。 |
| `backend/app/workers/article_generation.py` | arq worker 调用入口，执行 `ArticleCreationRunner`。 |
| `backend/app/workers/arq_worker.py` | arq WorkerSettings、Redis DSN、任务函数列表。 |
| `backend/migrations/` | Alembic 迁移脚本。 |
| `backend/tests/` | 后端测试，覆盖认证、会员、支付、文章、创作 workflow、素材、日志和编辑智能。 |
| `backend/evals/` | 编辑智能评测样例数据。 |

### 前端目录

| 路径 | 职责 |
| --- | --- |
| `frontend/src/main.ts` | Vue 应用入口，注册路由、Pinia 和 Element Plus 组件。 |
| `frontend/src/App.vue` | 应用根组件。 |
| `frontend/src/router/index.ts` | 页面路由、登录态守卫、管理员权限守卫和历史地址重定向。 |
| `frontend/src/stores/auth.ts` | 登录态、当前用户、CSRF、会员信息初始化。 |
| `frontend/src/stores/articleRuns.ts` | 创作任务创建、详情、取消、HITL 恢复和 SSE 订阅。 |
| `frontend/src/api/http.ts` | 请求封装、Cookie、CSRF、JSON 和 Blob 下载能力。 |
| `frontend/src/api/auth.ts` | 认证和账户接口客户端。 |
| `frontend/src/api/articles.ts` | 文章、版本、素材、AI 编辑、素材包接口客户端。 |
| `frontend/src/api/articleRuns.ts` | 创作任务和 SSE 相关接口客户端。 |
| `frontend/src/api/billing.ts` | 会员、套餐、Checkout、订单和门户接口客户端。 |
| `frontend/src/api/admin.ts` | 管理后台接口客户端。 |
| `frontend/src/views/HomeView.vue` | 首页选题入口。 |
| `frontend/src/views/AuthView.vue` | 登录和注册页。 |
| `frontend/src/views/WorkspaceView.vue` | 创作创建态、生成态、完成态编辑的核心页面。 |
| `frontend/src/views/ArticleLibraryView.vue` | 文章库和归档操作。 |
| `frontend/src/views/BillingView.vue` | 会员中心。 |
| `frontend/src/views/BillingOrdersView.vue` | 历史订单。 |
| `frontend/src/views/AdminView.vue` | 管理后台。 |
| `frontend/src/layouts/AppShell.vue` | 顶部导航、用户头像菜单和页面壳。 |
| `frontend/src/components/AgentTimeline.vue` | 展示 5 个智能体执行阶段和状态。 |
| `frontend/src/components/ArticleEditorPane.vue` | 完成稿展示、AI 编辑和导出相关交互。 |
| `frontend/src/components/AssetStrategyPanel.vue` | 素材来源、provider、fallback、质量和修订操作展示。 |
| `frontend/src/components/EditorialQualityPanel.vue` | 编辑质量报告展示。 |
| `frontend/src/config/articleStyles.ts` | 文章风格预设。 |
| `frontend/src/types/` | 认证、文章、任务等 TypeScript 类型。 |
| `frontend/src/utils/` | Markdown 素材处理、页面兼容清理等工具。 |

### 文档目录

| 路径 | 职责 |
| --- | --- |
| `docs/api/` | 后端接口文档，供前端联调和后续开发使用。 |
| `docs/design/` | 架构、模块、功能和重构设计方案。 |
| `docs/plans/` | 阶段计划和批次拆分。 |
| `docs/status/` | 当前实现状态、已验证范围、已知限制和下一步建议。 |

## 快速开始

下面命令默认在 macOS/Linux shell 中执行。Windows 用户可使用 WSL 或自行替换虚拟环境激活命令。

### 1. 克隆并进入项目

```bash
git clone <your-repo-url> ai-article-creator
cd ai-article-creator
```

如果你已经在本仓库中，直接从下一步开始。

### 2. 准备后端环境

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
cp .env.example .env
```

本地想先跑通页面和流程，可以把 `backend/.env` 中的任务模式改成：

```bash
ARTICLE_GENERATION_DISPATCH_MODE=local
ASSET_PROVIDER_MOCK_MODE=true
```

如果暂时没有真实大模型 key，可以保持 `DEEPSEEK_API_KEY=` 为空。后端会使用本地确定性 fallback，便于开发和验收流程，但生成质量不代表真实模型效果。

### 3. 准备数据库

推荐使用 MySQL 8。本地示例：

```sql
CREATE DATABASE article_creator CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'article_creator'@'localhost' IDENTIFIED BY 'article_creator';
GRANT ALL PRIVILEGES ON article_creator.* TO 'article_creator'@'localhost';
FLUSH PRIVILEGES;
```

确认 `backend/.env` 中连接串匹配：

```bash
DATABASE_URL=mysql+asyncmy://article_creator:article_creator@localhost:3306/article_creator
```

执行迁移：

```bash
cd backend
.venv/bin/alembic upgrade head
```

### 4. 启动后端 API

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

默认地址：

- API：`http://127.0.0.1:8000/api`
- OpenAPI JSON：`http://127.0.0.1:8000/api/openapi.json`
- Swagger UI：`http://127.0.0.1:8000/api/docs`
- ReDoc：`http://127.0.0.1:8000/api/redoc`
- 本地素材：`http://127.0.0.1:8000/generated-assets/...`

### 5. 准备前端环境

另开一个终端：

```bash
cd frontend
npm install
cp .env.example .env.local
```

本地默认使用 Vite 同源代理：

```bash
VITE_API_BASE_URL=
VITE_API_PROXY_TARGET=http://127.0.0.1:8000
```

### 6. 启动前端

```bash
cd frontend
npm run dev
```

默认地址：

- 前端：`http://localhost:5173`
- `/api` 代理到后端 `http://127.0.0.1:8000`
- `/generated-assets` 代理到后端本地素材目录

### 7. 本地体验创作流程

1. 打开 `http://localhost:5173`。
2. 注册或登录。
3. 在首页输入一个选题，例如：`2026 年 AI Agent 如何改变个人工作流`。
4. 进入创作工作台。
5. 选择文章风格和可用配图来源。
6. 点击生成标题和大纲。
7. 选择标题。
8. 确认大纲。
9. 等待正文和素材生成。
10. 在完成态工作台查看文章、下载素材包或使用 AI 编辑助手。

## 配置说明

### 后端核心配置

配置模板位于 `backend/.env.example`。本地开发复制为 `backend/.env`，真实密钥只写入 `.env`，不要提交到 Git。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ENVIRONMENT` | `local` | 运行环境，可为 `local`、`test`、`production`。 |
| `DATABASE_URL` | MySQL 本地连接串 | 主数据库连接。部署平台占用变量名时可用 `ARTICLE_CREATOR_DATABASE_URL`。 |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis 连接，arq worker 和管理端指标缓存使用。 |
| `ARTICLE_GENERATION_DISPATCH_MODE` | `disabled` | `disabled` 只创建任务不执行；`local` 用 FastAPI 后台任务；`arq` 用 Redis worker。 |
| `CORS_ORIGINS` | 本地前端端口 | 允许跨域的前端地址，生产必须改为真实域名。 |
| `BOOTSTRAP_ADMIN_EMAIL` | `admin@example.com` | 管理员初始化邮箱相关配置。 |
| `SESSION_COOKIE_NAME` | `aiac_session` | 登录 Session Cookie。 |
| `CSRF_COOKIE_NAME` | `aiac_csrf` | CSRF Cookie。 |
| `COOKIE_SECURE` | `false` | 生产 HTTPS 必须设为 `true`。 |

### AI 文本生成配置

| 变量 | 说明 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 真实调用 DeepSeek 时填写。为空时使用本地确定性 fallback。 |
| `DEEPSEEK_BASE_URL` | 默认 `https://api.deepseek.com`。 |
| `DEEPSEEK_MODEL_FAST` | 标题、大纲、配图分析等快速任务默认模型。 |
| `DEEPSEEK_MODEL_PRO` | 正文生成等强能力任务默认模型。 |
| `AI_REQUEST_TIMEOUT_SECONDS` | 非流式 AI 请求超时。 |
| `AI_STREAM_READ_TIMEOUT_SECONDS` | 流式读取空闲超时。 |
| `AI_TRANSPORT_MAX_RETRIES` | SDK 传输层重试次数。 |
| `AI_SEMANTIC_MAX_RETRIES` | 结构化输出语义修复重试次数。 |

### 配图和素材配置

| 变量 | 说明 |
| --- | --- |
| `ASSET_PROVIDER_MOCK_MODE` | `true` 时所有 provider 生成本地可验证素材，不调用外部 API。 |
| `ASSET_STORAGE_BACKEND` | `local` 或 `tencent_cos`。 |
| `GENERATED_ASSETS_DIR` | 本地素材落盘目录，默认 `generated-assets`。 |
| `GENERATED_ASSETS_URL_PATH` | 本地素材访问路径，默认 `/generated-assets`。 |
| `MAX_ASSET_SLOTS_PER_ARTICLE` | 单篇文章最大素材槽位数。 |
| `ASSET_GENERATION_MAX_CONCURRENCY` | 多槽位并发生成上限。 |
| `ASSET_QUALITY_GATE_ENABLED` | 是否启用素材质量门。 |
| `IMAGE_PROVIDER_POLICY_CONFIG` | provider 启停、必需配置、成本层级策略，可填 JSON/YAML 字符串或路径。 |
| `IMAGE_FALLBACK_POLICY_CONFIG` | 按 `visual_type` 配置 fallback chain。 |
| `PEXELS_API_KEY` | Pexels 图库。 |
| `UNSPLASH_ACCESS_KEY` | Unsplash 图库。 |
| `PIXABAY_API_KEY` | Pixabay 图库。 |
| `OPENVERSE_CLIENT_ID` / `OPENVERSE_CLIENT_SECRET` | Openverse 认证，可选。 |
| `OPENAI_API_KEY` | OpenAI Images 和后续 OpenAI 能力。 |
| `GEMINI_API_KEY` | Gemini Nano Banana 生图。 |
| `MERMAID_CLI_PATH` | Mermaid CLI 路径，真实渲染 Mermaid 时需要可执行 `mmdc`。 |
| `ICONIFY_API_BASE_URL` | Iconify API。 |
| `GIPHY_API_KEY` | GIPHY 表情包。 |
| `IMGFLIP_USERNAME` / `IMGFLIP_PASSWORD` | Imgflip 表情包。 |
| `BING_SEARCH_API_KEY` | Bing 图片搜索。 |
| `COS_SECRET_ID` 等 | 腾讯云 COS 存储配置。 |

### Stripe 和会员配置

| 变量 | 说明 |
| --- | --- |
| `STRIPE_SECRET_KEY` | Stripe secret key。 |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signing secret。 |
| `STRIPE_PRICE_VIP_MONTHLY` | VIP 月付 Price ID。 |
| `STRIPE_PRICE_VIP_YEARLY` | VIP 年付 Price ID。 |
| `STRIPE_PRICE_VIP_LIFETIME` | VIP 永久会员 Price ID。 |
| `BILLING_RETURN_URL` | Checkout 完成或取消后返回前端地址。 |
| `FREE_ARTICLE_GENERATION_LIMIT` | 免费用户文章生成额度。 |
| `FREE_STOCK_SEARCH_LIMIT` | 免费用户图库搜索额度。 |
| `FREE_ALLOWED_IMAGE_PROVIDERS` | 免费用户允许使用的 provider。 |
| `VIP_ALLOWED_IMAGE_PROVIDERS` | VIP 用户允许使用的 provider。 |
| `VIP_MAX_CONCURRENT_RUNS` | VIP 最大并发创作任务数。 |
| `VIP_MAX_ASSET_SLOTS_PER_ARTICLE` | VIP 单篇文章最大素材槽位数。 |
| `ADMIN_MEMBERSHIP_BYPASS_ENABLED` | 管理员是否跳过会员额度限制，默认 `false`；本地 demo 或运营补偿需显式开启。 |
| `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED` | 是否记录脱敏后的结构化 input/output payload，默认 `false`；生产需按隐私策略显式开启。 |
| `AGENT_EXECUTION_LOG_PROMPT_ENABLED` | 是否记录脱敏和截断后的 prompt，默认 `false`；生产需按隐私策略显式开启。 |

### 前端配置

配置模板位于 `frontend/.env.example`。本地开发复制为 `frontend/.env.local`。

| 变量 | 说明 |
| --- | --- |
| `VITE_API_BASE_URL` | 浏览器直接请求的 API base URL。本地建议留空，使用同源代理。 |
| `VITE_API_PROXY_TARGET` | Vite 代理目标，默认 `http://127.0.0.1:8000`。 |

## 运行方式

### 模式一：本地最小闭环

适合前后端联调，不需要 Redis worker：

```bash
# backend/.env
ARTICLE_GENERATION_DISPATCH_MODE=local
ASSET_PROVIDER_MOCK_MODE=true
DEEPSEEK_API_KEY=
```

启动：

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm run dev
```

### 模式二：只创建任务，不执行生成

适合测试任务创建、权限、额度和 API 行为：

```bash
# backend/.env
ARTICLE_GENERATION_DISPATCH_MODE=disabled
```

这种模式下 `POST /api/articles/runs` 会创建任务，但不会自动进入智能体生成。

### 模式三：Redis + arq worker

适合接近生产的异步生成链路：

```bash
# backend/.env
ARTICLE_GENERATION_DISPATCH_MODE=arq
REDIS_URL=redis://localhost:6379/0
```

启动 API：

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

另开终端启动 worker：

```bash
cd backend
.venv/bin/arq app.workers.arq_worker.WorkerSettings
```

### 模式四：真实 AI 和真实图库

适合验收真实生成质量：

```bash
# backend/.env
ARTICLE_GENERATION_DISPATCH_MODE=local
ASSET_PROVIDER_MOCK_MODE=false
DEEPSEEK_API_KEY=<your_deepseek_key>
PEXELS_API_KEY=<your_pexels_key>
```

如果启用更多 provider，继续填写对应 key。没有配置的 provider 会按策略跳过或 fallback。

## 测试与质量检查

### 后端

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m pytest
```

常用定向测试：

```bash
cd backend
.venv/bin/python -m pytest tests/test_article_generation_workflow.py -q
.venv/bin/python -m pytest tests/test_articles_api.py -q
.venv/bin/python -m pytest tests/test_multi_source_image_services.py -q
```

迁移检查示例：

```bash
cd backend
DATABASE_URL=sqlite+aiosqlite:////tmp/ai_article_creator_migration_check.sqlite \
  .venv/bin/alembic upgrade head
```

### 前端

```bash
cd frontend
npm run test:unit
npm run build
```

常用定向测试：

```bash
cd frontend
npm run test:unit -- WorkspaceView.test.ts
npm run test:unit -- ArticleLibraryView.test.ts
npm run test:unit -- AppShell.test.ts
```

### 全仓库基础检查

```bash
git diff --check
```

建议在准备提交前至少执行：

```bash
cd backend && .venv/bin/ruff check app tests && .venv/bin/python -m pytest
cd ../frontend && npm run test:unit && npm run build
cd .. && git diff --check
```

## 部署说明

当前仓库没有内置 `Dockerfile` 或 `docker-compose.yml`，部署时可以按以下进程拆分自行构建容器或使用进程管理器。

### 生产组件

| 组件 | 建议 |
| --- | --- |
| 前端 | `npm run build` 后将 `frontend/dist` 部署到静态站点、CDN 或 Nginx。 |
| 后端 API | 使用 Uvicorn/Gunicorn 运行 FastAPI 应用。 |
| Worker | 独立运行 `arq app.workers.arq_worker.WorkerSettings`。 |
| 数据库 | MySQL 8，生产迁移前做好备份。 |
| Redis | 用于 arq 队列和缓存。 |
| 素材存储 | 生产建议使用腾讯云 COS 或等价对象存储，并配置 CDN 域名。 |
| Stripe Webhook | 配置为 `POST /api/billing/stripe/webhook`。 |

### 后端生产启动示例

```bash
cd backend
.venv/bin/python -m pip install -e .
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

worker：

```bash
cd backend
.venv/bin/arq app.workers.arq_worker.WorkerSettings
```

### 前端生产构建

```bash
cd frontend
npm ci
npm run build
```

如果生产前端和后端同域反向代理，建议：

```bash
VITE_API_BASE_URL=
```

并由 Nginx 或网关将 `/api` 和 `/generated-assets` 转发到后端。如果前后端不同域，则配置：

```bash
VITE_API_BASE_URL=https://api.example.com
```

同时后端 `CORS_ORIGINS` 必须包含真实前端域名，生产 `COOKIE_SECURE=true`。

### 反向代理注意事项

- SSE 路径需要禁用代理缓冲，否则前端看不到实时事件。
- 后端已经为 SSE 响应设置 `X-Accel-Buffering: no`，Nginx 侧仍建议显式关闭对应 location 的 buffering。
- `/generated-assets` 如果走后端静态目录，需要代理到后端；如果使用 COS/CDN，则素材 URL 可以直接指向公网对象存储域名。
- Stripe webhook 必须能被 Stripe 访问，且不能被普通登录态 CSRF 中间件拦截。

## 接口与文档索引

### 在线接口文档

后端启动后访问：

- Swagger UI：`http://127.0.0.1:8000/api/docs`
- ReDoc：`http://127.0.0.1:8000/api/redoc`
- OpenAPI JSON：`http://127.0.0.1:8000/api/openapi.json`

### 仓库文档

| 文档 | 内容 |
| --- | --- |
| `backend/README.md` | 后端配置、运行、迁移、AI、Stripe、素材和存储配置细节。 |
| `frontend/README.md` | 前端运行、配置、代理和验证命令。 |
| `SECURITY.md` | 漏洞报告、安全边界和密钥泄露处置。 |
| `CONTRIBUTING.md` | 贡献流程、本地开发、验证和 PR 要求。 |
| `CHANGELOG.md` | 版本变化和安全更新记录。 |
| `docs/api/backend-initial-api.md` | 后端基础接口。 |
| `docs/api/user-module-api.md` | 用户模块接口。 |
| `docs/api/vip-membership-api.md` | VIP 会员和支付接口。 |
| `docs/api/ai-core-creation-api.md` | AI 核心创作接口。 |
| `docs/design/ai-article-creator-platform-design.md` | 平台总体设计。 |
| `docs/design/ai-core-creation-workflow-design.md` | AI 核心创作流程设计。 |
| `docs/design/article-agent-orchestration-refactor-design.md` | 多智能体编排重构设计。 |
| `docs/design/article-multi-source-image-service-design.md` | 多来源图片服务设计。 |
| `docs/design/article-human-ai-collaboration-extension-design.md` | 人机协作和 AI 编辑扩展设计。 |
| `docs/design/open-source-readiness-and-security-design.md` | 开源就绪、安全治理和发布前验收方案。 |
| `docs/process/release-checklist.md` | 开源发布和生产发布检查清单。 |
| `docs/status/ai-core-creation-implementation-status.md` | AI 核心创作当前实现状态。 |
| `docs/status/open-source-readiness-implementation-status.md` | 开源就绪与安全治理实现状态。 |
| `docs/status/frontend-initialization-status.md` | 前端当前实现状态。 |
| `docs/status/backend-initialization-status.md` | 后端当前实现状态。 |

## 开源安全自检

正式公开仓库前，至少完成以下检查：

```bash
git status --short --untracked-files=all
git ls-files
go run github.com/zricethezav/gitleaks/v8@latest detect --redact --source . --config .gitleaks.toml
cd backend && .venv/bin/ruff check app tests
cd backend && .venv/bin/python -m pytest
npm run test:unit --prefix frontend
npm run build --prefix frontend
npm audit --prefix frontend --audit-level=moderate
```

检查重点：

- `git ls-files` 中不能出现 `.env`、`.env.local`、数据库文件、生成素材、虚拟环境、构建产物或临时日志。
- 真实 API key、Stripe secret、Webhook secret、云厂商密钥、OAuth client secret 和私钥只能存在于本地 `.env`、部署平台 secret store 或 GitHub Secrets。
- 前端只允许使用可公开的 `VITE_` 配置，不要把服务端密钥放进前端环境变量。
- 生产部署必须设置真实 `CORS_ORIGINS`，HTTPS 环境必须设置 `COOKIE_SECURE=true`。
- GitHub 仓库公开后，手动开启 secret scanning、push protection、Dependabot alerts 和 branch protection。

## 贡献指南

### 开发原则

- 先理解已有设计和状态文档，再改代码。
- 优先延续现有模块边界和命名风格。
- 后端业务规则必须在服务层或更靠近后端的地方校验，前端只能作为体验优化。
- API 行为变化必须同步 `docs/api/`。
- 用户可见功能完成必须同步 `docs/status/`。
- 涉及数据库模型变化必须新增 Alembic 迁移。
- 涉及外部 provider 的实现必须考虑无 key、本地 mock、超时、非图片响应、版权 metadata 和 fallback。
- 涉及额度、权限、支付、审计、session、CSRF 的变更必须补充边界测试。

### 推荐开发步骤

1. 阅读相关设计文档和状态文档。
2. 明确本次变更的验收标准。
3. 如果是 bugfix，先补回归测试。
4. 修改后端或前端代码。
5. 同步 API 文档或状态文档。
6. 运行风险匹配的验证命令。
7. 检查 `git diff --check`。
8. 提交人工测试说明，等待 Human QA。

### 代码风格

后端：

- Python 版本：3.11+。
- 使用类型注解和 Pydantic v2 模型。
- SQLAlchemy 使用 async session。
- 不在并发 task 中共享同一个 `AsyncSession` 做写操作。
- 业务错误使用 `AppError`，避免散落未结构化异常响应。
- 外部 API 调用必须做超时、错误归一化和 fallback。

前端：

- 使用 Vue 3 SFC 和 TypeScript。
- API 请求走 `src/api/` 客户端，不在组件里散写 fetch。
- 跨页面状态放 Pinia，纯展示状态留在组件内部。
- 路由权限统一走 `router.beforeEach` 和 auth store。
- 写接口携带 CSRF，由 HTTP 客户端统一处理。
- 组件测试覆盖关键交互，不只测静态渲染。

## 分支、提交、PR 与发布流程

### 分支规范

建议使用以下分支命名：

| 类型 | 示例 |
| --- | --- |
| 功能 | `codex/feature-article-export` |
| 修复 | `codex/fix-asset-revision-permission` |
| 文档 | `codex/docs-readme-architecture` |
| 重构 | `codex/refactor-agent-orchestrator` |
| 验证 | `codex/qa-human-ai-collaboration` |

项目内默认禁止自动提交、推送、创建 PR 或部署，除非维护者明确要求。

### Commit 规范

提交说明默认使用中文，并尽量包含：

- 本次提交目的。
- 主要改动点。
- 影响范围。
- 用户可见变化。
- 重要实现细节。
- 兼容性或迁移注意事项。
- 已执行验证命令和结果。

示例：

```text
完善项目 README 架构与工作流说明

- 新增项目总览、背景目标、核心价值和技术栈说明
- 补充 Mermaid 总体架构图、分层架构图和创作状态机
- 梳理用户请求到成稿的端到端业务流程、数据流和事件流
- 补充后端、前端、文档目录职责和本地快速开始命令
- 增加贡献指南、分支规范、PR 流程、发布流程和 FAQ

验证：
- git diff --check 通过
```

### PR 流程

建议 PR 描述包含：

- 背景和目标。
- 变更摘要。
- 影响范围。
- 数据库迁移说明。
- API 文档和状态文档更新情况。
- 验证命令和结果。
- 浏览器验收截图或路径，如果涉及前端。
- 已知限制和后续建议。

PR 合并前建议检查：

- 后端测试和 Ruff 通过。
- 前端单元测试和构建通过。
- API 文档、状态文档和 README 如需更新已同步。
- 没有提交 `.env`、真实密钥、测试账号密码或临时大文件。
- 数据库迁移可重复执行并兼容现有数据。

### 版本发布流程

1. 确认目标分支代码已合并并完成 Human QA。
2. 检查数据库迁移和回滚策略。
3. 更新版本号和发布说明，如果项目引入正式版本文件。
4. 执行完整验证：

```bash
cd backend && .venv/bin/ruff check app tests && .venv/bin/python -m pytest
cd ../frontend && npm run test:unit && npm run build
```

5. 部署后端 API。
6. 执行 Alembic 迁移。
7. 启动或滚动更新 worker。
8. 部署前端静态资源。
9. 配置或确认 Stripe webhook、CORS、Cookie、对象存储和 CDN。
10. 做生产冒烟测试：
    - 登录。
    - 创建一篇测试文章。
    - 确认 SSE 实时事件。
    - 确认素材可访问。
    - 确认文章库和编辑页可打开。
    - 确认会员中心和订单状态正常。
11. 观察错误日志、worker 日志、Stripe webhook、Agent metrics 和用户反馈。

## 常见问题 FAQ

### 1. 根目录为什么以前没有 README？

此前后端和前端各自有 README，架构、流程和状态信息主要沉淀在 `docs/`。根 README 用于把新人需要的总览、架构、流程、运行和协作规范集中到一个入口。

### 2. 没有 `DEEPSEEK_API_KEY` 能跑吗？

可以。`DEEPSEEK_API_KEY` 为空时，后端会使用本地确定性 fallback，适合开发和浏览器验收。但内容质量不是真实模型效果。

### 3. 为什么创建任务后没有继续生成？

检查 `ARTICLE_GENERATION_DISPATCH_MODE`：

- `disabled`：只创建任务，不执行生成。
- `local`：由 FastAPI `BackgroundTasks` 在响应后继续执行，适合本地。
- `arq`：需要 Redis 和独立 worker。

本地推荐：

```bash
ARTICLE_GENERATION_DISPATCH_MODE=local
```

### 4. 使用 `arq` 模式时任务卡住怎么办？

检查：

- Redis 是否启动。
- `REDIS_URL` 是否正确。
- worker 是否运行：

```bash
cd backend
.venv/bin/arq app.workers.arq_worker.WorkerSettings
```

- 后端和 worker 是否读取同一份 `.env`。
- `article_runs.status` 和 `article_run_events` 中是否有失败事件。

### 5. 前端登录后创建任务还是 401 或 CSRF 错误怎么办？

本地开发推荐让浏览器访问 `http://localhost:5173`，并通过 Vite 同源代理访问 `/api`。不要在同一次会话里混用 `localhost` 和 `127.0.0.1`，否则 Cookie 归属可能不一致。

推荐前端配置：

```bash
VITE_API_BASE_URL=
VITE_API_PROXY_TARGET=http://127.0.0.1:8000
```

### 6. 前端图片 404 怎么办？

本地素材通过后端 `/generated-assets` 暴露，Vite 也需要代理该路径。确认：

- 后端已启动。
- `GENERATED_ASSETS_DIR=generated-assets`。
- `GENERATED_ASSETS_URL_PATH=/generated-assets`。
- `frontend/vite.config.ts` 中 `/generated-assets` 代理目标正确。

### 7. 免费用户为什么不能选择某些图片来源？

图片 provider 受会员权益控制。免费用户默认只能使用 `svg`、`mermaid`、`iconify`、`openverse`、`pexels` 等配置允许的来源。VIP 可使用更多图库、AI 生图和表情包来源。前端会禁用不可用选项，后端仍会做最终校验。

### 8. 如何测试所有图片 provider，但不申请第三方 key？

使用 mock 模式：

```bash
ASSET_PROVIDER_MOCK_MODE=true
MAX_ASSET_SLOTS_PER_ARTICLE=13
```

这样 provider 会生成本地可验证素材，不调用第三方 API。

### 9. Mermaid 图真实渲染失败怎么办？

真实 Mermaid 渲染需要 `MERMAID_CLI_PATH` 指向可执行的 `mmdc`。如果未安装或不可执行，策略层会跳过 Mermaid 或 fallback 到 SVG。开发阶段可开启 `ASSET_PROVIDER_MOCK_MODE=true`。

### 10. Stripe 本地 webhook 怎么测？

使用 Stripe CLI 监听并转发：

```bash
stripe listen --forward-to localhost:8000/api/billing/stripe/webhook
```

将输出的 `whsec_...` 写入：

```bash
STRIPE_WEBHOOK_SECRET=whsec_xxx
```

### 11. 后端测试为什么使用 SQLite 也能跑？

测试通过依赖覆盖和 `aiosqlite` 使用 SQLite 内存或临时库，方便快速验证业务逻辑。生产和联调仍建议使用 MySQL 8，并通过 Alembic 管理 schema。

### 12. 数据库迁移失败怎么办？

先确认：

- `DATABASE_URL` 指向正确环境。
- 当前用户有迁移所需权限。
- 生产库已备份。
- 本地可用临时 SQLite 或测试 MySQL 跑通迁移。

常用命令：

```bash
cd backend
.venv/bin/alembic current
.venv/bin/alembic upgrade head
```

### 13. 文章删除是物理删除吗？

不是。文章删除采用归档语义，调用 `POST /api/articles/{article_id}/archive` 后默认列表不再展示，但文章版本、素材和任务事件不会被物理删除。

### 14. SSE 事件为什么需要历史回放？

创作任务可能持续较久，用户刷新页面或网络断开后需要恢复上下文。后端会从 `article_run_events` 回放历史事件，再通过 `follow=true` 继续读取新事件。

### 15. AI 编辑助手会直接覆盖文章吗？

不会。AI 编辑建议默认只生成结构化建议。用户点击应用后，后端会创建新的 `ArticleVersion` 并更新当前版本。

### 16. 素材“移除”后为什么要创建新文章版本？

正文 Markdown 中包含图片引用。移除素材不仅要更新素材 metadata，还要从当前正文版本中删除对应图片块和 caption，因此需要创建新的文章版本以保持可追溯。

### 17. 生产为什么建议使用 COS 或对象存储？

本地 `generated-assets` 适合开发。生产多实例部署时，本地磁盘不共享且不适合长期存储。对象存储可以提供稳定 URL、CDN、缓存控制和扩展性。

### 18. 后端接口变化应该改哪里？

至少同步：

- 后端代码和测试。
- `docs/api/` 对应接口文档。
- 如果是用户可见功能，还要更新 `docs/status/`。
- 如果影响新人使用或架构理解，再同步根 `README.md`。

### 19. 如何快速定位创作失败？

建议按顺序查看：

1. `article_runs.status`、`error_code`、`error_message`。
2. `article_run_events` 中最后几条事件。
3. `agent_execution_logs` 中失败 Agent 的耗时、错误和 payload 摘要。
4. worker 日志。
5. 外部 provider key、额度、超时和网络错误。

### 20. 当前还没有完成哪些长期能力？

根据现有状态文档，长期可继续扩展：

- 更完整的 LangGraph checkpoint 和可恢复工作流。
- Redis Stream 阻塞订阅替代 MySQL follow 轮询。
- 公众号、WordPress、Medium 等平台一键发布。
- 团队空间、多人协作和审批流。
- 更完整的 HTML 导出、富文本编辑和平台模板。
- 更细粒度的成本分析、A/B 测试和智能体效果评测。
