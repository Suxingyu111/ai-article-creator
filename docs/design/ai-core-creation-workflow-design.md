# AI 核心创作流程设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：DeepSeek 大模型接入、5 个智能体串行协作、SSE 实时事件、异步创作任务、文章管理页面
- 创建日期：2026-05-19
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-19 | Review | 创建 AI 核心创作流程正式设计方案，覆盖大模型接入、5 个智能体、异步任务、SSE、文章管理页面和分批实施计划。 |
| v0.2 | 2026-05-20 | Approved | 用户明确要求按当前设计继续实现，设计进入执行状态；默认采用 `hitl_mode=auto` 自动闭环，同时保留 `hitl_mode=required` 人工确认。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经完成后端基础骨架、用户模块、会员权益与配额基础能力、创作任务初始化接口、前端创作工作台雏形和文章库样例页面。下一阶段的核心目标是让平台真正具备 AI 自动创作能力：用户输入一个选题后，系统通过多个智能体串行协作，自动生成一篇包含标题、大纲、正文和配图的完整图文文章。

这一阶段不是单纯接入一次大模型调用，而是要建立可长期演进的创作流水线。系统需要支持异步任务、实时进度、流式正文、结构化输出、错误恢复、用户文章管理和后续局部编辑。

### 1.2 核心目标

- 使用 OpenAI Python SDK 的 OpenAI 兼容模式快速接入 DeepSeek 大模型。
- 建立 5 个智能体串行协作流程：标题生成、大纲生成、正文创作、配图分析、配图生成。
- 支持大纲和正文的流式输出，让前端能展示类似打字机的实时生成体验。
- 使用 arq + Redis 承载异步创作任务，避免长时间占用 API 请求线程。
- 使用 SSE 向前端推送任务状态、智能体状态、token 增量、素材进度、失败和重试事件。
- 基于现有 `articles`、`article_versions`、`article_runs`、`article_run_events`、`assets`、`agent_execution_logs` 完成可追踪的内容持久化。
- 将文章库页面从静态样例升级为真实文章管理入口。

### 1.3 非目标

本阶段暂不实现以下能力：

- 多人协作、团队空间和审批流。
- 公众号、WordPress、Medium 等平台一键发布。
- 完整 SEO 竞争分析和热点选题分析。
- 复杂工作流可视化编排器。
- AI 生图的高级编辑、局部重绘和多轮图像精修。
- 分布式 LangGraph 持久化恢复的完整能力。首版可以先用自研串行 runner，保留 LangGraph 接入空间。

## 2. 当前项目事实

### 2.1 已有后端基础

当前后端已经具备以下事实基础：

- FastAPI 应用入口、统一错误处理、认证依赖和 CSRF 保护已经建立。
- `POST /api/articles/runs` 可以创建 `Article` 与 `ArticleRun`。
- 创作任务创建已接入用户登录态、会员权益检查、文章生成额度扣减和 `quota_transactions` 流水。
- `GET /api/articles/runs/{run_id}/events` 已能基于 MySQL `article_run_events` 做历史事件回放。
- `resume-title` 与 `resume-outline` 已实现状态校验和反馈写入，但还没有真实恢复 AI 工作流。
- `backend/app/workers/arq_worker.py` 已预留 arq worker 配置入口，但还未注册任务函数。
- `ArticleRun.status` 已包含 `created`、`running`、`waiting_title`、`waiting_outline`、`generating_body`、`generating_assets`、`completed`、`failed`、`cancelled`。

### 2.2 已有前端基础

当前前端已经具备以下事实基础：

- `NewCreationView` 已提供选题、目标读者、语气、发布平台、期望字数、配图偏好表单。
- `WorkspaceView` 已有创作工作台布局，包括 Agent 时间线、标题确认、大纲编辑、正文编辑和配图策略区域。
- `ArticleLibraryView` 目前还是静态样例，需要改为真实文章列表。
- Pinia `articleRuns` store 已包含创建任务、加载任务、取消任务、恢复标题、恢复大纲和 EventSource 订阅逻辑。

### 2.3 设计约束

- 本阶段必须延续现有 `article_runs` 状态机，不轻易另起新的任务模型。
- 所有创作任务、文章、素材、事件都必须按 `user_id` 做用户隔离。
- 写接口必须继续遵守 session 登录态和 CSRF 规则。
- 接口变更完成后必须同步 `docs/api/`，功能批次完成后必须同步 `docs/status/`。
- Git 提交、推送、PR、部署仍需用户明确要求后才执行。

## 3. 外部依据与版本假设

### 3.1 DeepSeek OpenAI 兼容模式

DeepSeek 官方文档说明 DeepSeek API 支持 OpenAI 兼容格式。当前推荐配置：

| 配置项 | 建议值 |
| --- | --- |
| OpenAI compatible `base_url` | `https://api.deepseek.com` |
| API key 环境变量 | `DEEPSEEK_API_KEY` |
| 快速模型 | `deepseek-v4-flash` |
| 强能力模型 | `deepseek-v4-pro` |

截至 2026-05-19，DeepSeek 文档标注 `deepseek-chat` 和 `deepseek-reasoner` 将于 2026-07-24 废弃。因此本项目新实现不应使用这两个旧模型名。

### 3.2 OpenAI Python SDK

OpenAI Python SDK 支持同步和异步客户端，并支持通过 `base_url`、`api_key`、`timeout`、`max_retries` 配置 OpenAI 兼容 provider。本文档建议使用 `AsyncOpenAI`：

```python
from openai import AsyncOpenAI

client = AsyncOpenAI(
    api_key=settings.deepseek_api_key,
    base_url=settings.deepseek_base_url,
    timeout=settings.ai_request_timeout_seconds,
    max_retries=settings.ai_transport_max_retries,
)
```

正文流式输出优先使用 `client.chat.completions.stream(...)`，通过 `content.delta` 事件收集增量文本，并同时推送到 SSE 事件通道。

### 3.3 FastAPI SSE

FastAPI 官方文档已经提供 SSE 支持方式。若项目实际 FastAPI 版本升级到支持 `fastapi.sse.EventSourceResponse`，可以直接使用 `ServerSentEvent`、`Last-Event-ID` 和内置 keep-alive。若继续保持当前依赖下限，则可以先沿用现有 `StreamingResponse`，手动格式化 SSE 帧。

设计上不绑定某一个响应类，统一要求是：

- 响应类型为 `text/event-stream`。
- 支持历史事件回放。
- 支持实时事件推送。
- 支持断线重连后的续传。
- 禁用代理缓冲。
- 任务进入终态后主动结束事件流。

### 3.4 arq 异步任务

arq 是基于 asyncio 和 Redis 的异步任务队列，适合本项目这种外部 API I/O 密集型任务。官方 API 支持 `enqueue_job(function, *args, _job_id=...)`，其中 `_job_id` 可以用于任务幂等。

本项目不建议用 FastAPI `BackgroundTasks` 承载完整文章生成，因为创作任务可能包含多次大模型调用、图库 API、对象存储上传、重试和状态恢复，应该运行在独立 worker 中。

## 4. 总体架构

### 4.1 架构原则

- API 层快速返回，长任务交给 worker。
- 任务状态和业务事实以 MySQL 为最终事实源。
- Redis 用于队列、实时事件、短期流式缓存和并发控制。
- SSE 面向前端展示，不能作为唯一持久化来源。
- 大模型调用统一从内部 `AIClient` 进入，禁止业务代码分散直接调用 SDK。
- 智能体输出先经过 Pydantic 校验，再写入数据库或进入下一节点。
- 对外部 API 调用做 provider 错误归一化，便于前端展示和后台统计。

### 4.2 架构图

```mermaid
flowchart LR
    User["用户浏览器"] --> FE["Vue 创作工作台"]
    FE --> API["FastAPI API"]
    FE --> SSE["SSE 事件订阅"]

    API --> DB[("MySQL")]
    API --> Redis[("Redis")]
    API --> Queue["arq enqueue_job"]

    Queue --> Worker["arq Worker"]
    Worker --> Runner["创作 Runner"]
    Runner --> AIClient["AIClient / AsyncOpenAI"]
    AIClient --> DeepSeek["DeepSeek OpenAI 兼容 API"]

    Runner --> AssetProvider["图库 / 图表 / 生图 Provider"]
    AssetProvider --> ObjectStorage["对象存储"]

    Runner --> EventPublisher["RunEventPublisher"]
    EventPublisher --> DB
    EventPublisher --> Redis
    SSE --> DB
    SSE --> Redis

    Runner --> VersionWriter["ArticleVersion Writer"]
    VersionWriter --> DB
```

### 4.3 模块划分

建议新增或完善以下后端模块：

| 模块 | 建议路径 | 职责 |
| --- | --- | --- |
| AI SDK 适配 | `backend/app/ai/client.py` | 封装 DeepSeek/OpenAI 兼容调用、流式输出、超时、重试、usage 记录。 |
| Prompt 模板 | `backend/app/ai/prompts/` | 管理 5 个智能体的 system/user prompt。 |
| 结构化 Schema | `backend/app/ai/schemas.py` | 定义标题、大纲、正文段落、配图计划等 Pydantic 输出模型。 |
| 创作 Runner | `backend/app/workflows/article_creation/runner.py` | 串行执行 5 个智能体，处理状态流转、事件发布、失败恢复。 |
| Agent 实现 | `backend/app/workflows/article_creation/agents.py` | 每个 Agent 的输入、调用、解析、校验和日志。 |
| 事件发布 | `backend/app/services/run_events.py` | 统一写 MySQL 事件与 Redis Stream。 |
| 文章版本写入 | `backend/app/services/article_versions.py` | 统一创建和更新 `ArticleVersion`。 |
| 素材服务 | `backend/app/services/assets.py` | 图库搜索、上传对象存储、`Asset` 入库。 |
| Worker 任务 | `backend/app/workers/article_generation.py` | 注册 arq 任务函数 `generate_article_run`。 |
| 文章管理 | `backend/app/api/routes/articles.py` | 文章库、文章详情、版本、归档、更新接口。 |

## 5. 5 个智能体设计

### 5.1 智能体总览

本阶段的 5 个智能体按用户需求固定为串行执行：

| 顺序 | 智能体 | 核心职责 | 推荐模型 | 输出形式 | 是否流式 |
| --- | --- | --- | --- | --- | --- |
| 1 | 标题生成 Agent | 根据选题生成爆款标题方案，并给出推荐标题。 | `deepseek-v4-flash` | JSON | 可选 |
| 2 | 大纲生成 Agent | 基于标题规划文章结构、章节目标和预计字数。 | `deepseek-v4-flash` | JSON + SSE 增量 | 是 |
| 3 | 正文创作 Agent | 根据大纲逐段生成 Markdown 正文。 | `deepseek-v4-pro` | Markdown + 段落元数据 | 是 |
| 4 | 配图分析 Agent | 阅读正文，规划配图位置、意图、关键词和 provider。 | `deepseek-v4-flash` | JSON | 否 |
| 5 | 配图生成 Agent | 调图库 API、生成图表或生图，并上传最终选中素材。 | 非 LLM 为主，可少量 LLM 辅助 | Asset 记录 + Markdown 引用 | 事件级 |

标题 Agent 内部可以先完成轻量 brief 分析，但不再把“选题理解 Agent”作为用户可见的第 6 个智能体，避免与本阶段固定 5 智能体需求冲突。

### 5.2 Agent 1：标题生成 Agent

#### 输入

- `topic`
- `audience`
- `tone`
- `target_platform`
- `expected_length`
- 用户会员能力摘要

#### 输出

```json
{
  "brief": {
    "topic": "AI 如何改变个人知识管理",
    "audience": "中文自媒体读者",
    "angle": "从信息收藏转向行动闭环",
    "tone": "专业但易懂"
  },
  "candidates": [
    {
      "id": "title_1",
      "title": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
      "style": "观点型",
      "reason": "突出变化和行动价值",
      "attraction_score": 88,
      "relevance_score": 92
    }
  ],
  "recommended_candidate_id": "title_1"
}
```

#### 状态与事件

- 开始：`agent.started`
- 候选标题生成：`title.candidates.created`
- 完成：`agent.completed`

#### HITL 策略

首版建议支持两种模式：

- 自动模式：默认选择 `recommended_candidate_id`，任务继续向大纲 Agent 执行。
- 人工确认模式：任务进入 `waiting_title`，前端展示候选标题，用户调用 `resume-title` 后继续。

为了降低首版实现复杂度，可以先启用自动模式，同时保留现有 `resume-title` 接口和状态机。

### 5.3 Agent 2：大纲生成 Agent

#### 输入

- 已确认标题
- 创作 brief
- 选题参数
- 平台约束
- 期望字数

#### 输出

```json
{
  "outline": [
    {
      "id": "section_1",
      "title": "为什么传统知识管理正在失效",
      "goal": "引出信息收藏与行动断层的痛点",
      "key_points": ["收藏越来越多", "回看越来越少", "行动闭环缺失"],
      "expected_words": 600,
      "visual_hint": "痛点对比图"
    }
  ],
  "summary": "文章采用问题提出、能力变化、实践路径三段结构。"
}
```

#### 流式策略

大纲既要最终结构化，也要让用户看到实时进展。建议采用：

- 模型输出过程通过 `agent.delta` 推送原始文本或阶段提示。
- 完整响应结束后解析 JSON，写入 `run.state_json["outline_candidates"]`。
- 若解析失败，触发结构化输出重试，前端收到 `agent.retrying`。

#### 状态与事件

- 开始：`agent.started`
- 大纲增量：`agent.delta`
- 大纲完成：`outline.created`
- 完成：`agent.completed`

#### HITL 策略

本阶段可以继续保留 `waiting_outline` 和 `resume-outline`，但建议在产品策略上提供配置：

- `hitl_mode=auto`：自动确认大纲，直接进入正文生成。
- `hitl_mode=required`：进入 `waiting_outline`，用户确认后继续。

如果目标是尽快完成“输入选题到完整文章”的闭环，首批实现建议默认 `auto`。

### 5.4 Agent 3：正文创作 Agent

#### 输入

- 已确认标题
- 已确认大纲
- 创作 brief
- 风格和平台约束
- 每节目标字数

#### 输出

正文输出以 Markdown 为主，并在内部保留段落元数据：

```json
{
  "sections": [
    {
      "section_id": "section_1",
      "title": "为什么传统知识管理正在失效",
      "markdown": "## 为什么传统知识管理正在失效\n\n很多人并不缺资料...",
      "word_count": 620
    }
  ],
  "full_markdown": "# AI 如何重塑个人知识管理\n\n..."
}
```

#### 流式策略

正文是用户体验最关键的流式阶段。建议：

- 按章节逐个调用模型，降低单次上下文和失败成本。
- 每个章节内通过 `content.delta` 事件实时推送。
- 前端将 `body.delta` 追加到当前编辑缓冲区，实现打字机效果。
- 后端不要每个 token 都写 MySQL；建议按章节完成写 checkpoint，或按 300-800ms 批量缓存。
- 所有章节完成后组装 `content_markdown`。

#### 状态与事件

- 进入正文阶段：`run.status.changed`，状态为 `generating_body`
- 章节开始：`body.section.started`
- token 增量：`body.delta`
- 章节完成：`body.section.completed`
- 正文完成：`body.completed`

### 5.5 Agent 4：配图分析 Agent

#### 输入

- 标题
- 大纲
- 正文 Markdown
- 用户配图偏好
- 会员权益与额度

#### 输出

```json
{
  "slots": [
    {
      "id": "asset_slot_1",
      "section_id": "section_1",
      "insert_after_heading": "为什么传统知识管理正在失效",
      "intent": "展示传统知识管理工具堆叠造成的混乱感",
      "provider": "pexels",
      "query": "knowledge management desk notes laptop",
      "alt_text": "桌面上堆满笔记与电子设备，象征知识管理混乱",
      "caption": "传统知识管理常常止步于信息收藏。",
      "priority": 1
    }
  ]
}
```

#### 策略要求

- 只规划必要图片，不追求每节都插图。
- 优先满足用户 `visual_preference`。
- 免费用户不应规划超出权益的 provider。
- Agent 输出必须经过 Pydantic 校验，避免 provider、slot id、section id 不合法。

#### 状态与事件

- 开始：`agent.started`
- 计划完成：`asset.plan.created`
- 完成：`agent.completed`

### 5.6 Agent 5：配图生成 Agent

#### 输入

- 配图计划
- 用户权益与剩余额度
- 文章正文
- 对象存储配置

#### 输出

- `assets` 表记录。
- 对象存储 URL。
- 带图片引用的最终 Markdown。
- `ArticleVersion.content_json` 中的结构化图片块。

#### Provider 策略

| Provider | 用途 | 首版策略 |
| --- | --- | --- |
| `pexels` | 真实图库图片 | 搜索候选，选择最相关 1-2 张，上传最终选中图。 |
| `mermaid` | 流程图、对比图 | 根据正文生成 Mermaid 源码，前端或后端渲染。 |
| `iconify` | 图标和小插画 | 适合列表、步骤、概念块。 |
| `giphy` | 表情包或动图 | 首版可低优先级，避免文章风格失控。 |
| `svg` | 简单概念图 | 生成可控 SVG，上传或内联保存。 |
| `nano_banana` | AI 生图 | 仅会员或有额度用户可用。 |

#### 上传策略

- 搜索阶段可以保留候选 metadata，但不上传全部候选。
- 只有最终选中的素材上传对象存储。
- 上传成功后写 `Asset.storage_url`。
- 上传失败时可以保留 `source_url` 作为降级，但必须标记 `metadata_json.persistence_status="source_only"`。

#### 状态与事件

- 开始：`agent.started`
- 单个槽位开始：`asset.slot.started`
- 候选搜索完成：`asset.candidates.created`
- 上传完成：`asset.completed`
- 全部素材完成：`asset.all_completed`

## 6. 创作任务状态机

### 6.1 状态定义

本阶段沿用现有 `RunStatus`：

| 状态 | 进入时机 | 允许操作 |
| --- | --- | --- |
| `created` | API 创建任务后，worker 尚未开始。 | 取消、订阅事件。 |
| `running` | worker 开始执行标题或大纲阶段。 | 取消、订阅事件。 |
| `waiting_title` | 标题需要用户确认。 | `resume-title`、取消。 |
| `waiting_outline` | 大纲需要用户确认。 | `resume-outline`、取消。 |
| `generating_body` | 正文流式生成中。 | 取消、订阅事件。 |
| `generating_assets` | 配图分析或生成中。 | 取消、订阅事件。 |
| `completed` | 已生成文章版本和素材。 | 查看、编辑、导出。 |
| `failed` | 任务失败且无法自动恢复。 | 查看错误、重试或新建任务。 |
| `cancelled` | 用户取消任务。 | 查看历史事件。 |

### 6.2 状态流转图

```mermaid
stateDiagram-v2
    [*] --> created
    created --> running: worker started
    running --> waiting_title: title HITL required
    waiting_title --> running: resume-title
    running --> waiting_outline: outline HITL required
    waiting_outline --> generating_body: resume-outline
    running --> generating_body: auto outline approved
    generating_body --> generating_assets: body completed
    generating_assets --> completed: version created
    created --> cancelled: cancel
    running --> cancelled: cancel
    waiting_title --> cancelled: cancel
    waiting_outline --> cancelled: cancel
    generating_body --> cancelled: cancel
    generating_assets --> cancelled: cancel
    running --> failed: unrecoverable error
    generating_body --> failed: unrecoverable error
    generating_assets --> failed: unrecoverable error
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

### 6.3 取消语义

取消任务时：

- API 将 `ArticleRun.status` 设置为 `cancelled`。
- worker 每个 Agent 开始前、每个章节开始前、每次外部 API 调用前后检查当前状态。
- 如果任务已取消，worker 停止后续执行并写入 `run.cancelled` 或 `worker.cancel_ack` 事件。
- 已经写入的部分事件和阶段产物保留，便于排查和后续恢复设计。

## 7. 异步任务设计

### 7.1 入队流程

`POST /api/articles/runs` 创建任务后新增入队步骤：

1. 创建 `Article`。
2. 创建 `ArticleRun`，状态为 `created`。
3. 扣减 `article_generation` 额度。
4. 写入 `run.created` 事件。
5. 调用 arq `enqueue_job("generate_article_run", run.id, _job_id=f"article-run:{run.id}")`。
6. 写入 `run.queued` 事件。
7. 提交事务。
8. 返回 `run_id`、`article_id`、`events_url`。

### 7.2 Worker 任务函数

建议任务签名：

```python
async def generate_article_run(ctx: dict, run_id: str) -> None:
    ...
```

职责：

- 打开独立数据库 session。
- 校验任务存在、属于未终态、未取消。
- 将状态从 `created` 更新为 `running`。
- 初始化 `ArticleCreationRunner`。
- 顺序执行 5 个智能体。
- 生成 `ArticleVersion`。
- 更新 `Article.current_version_id`、`Article.status`、`ArticleRun.status`。
- 写入完成或失败事件。

### 7.3 幂等策略

- 入队 `_job_id` 使用 `article-run:{run_id}`。
- worker 启动时如果任务已是 `completed`、`failed`、`cancelled`，直接退出。
- 每个关键阶段完成后将阶段产物写入 `run.state_json`。
- 如果 worker 被重启，首版可以先让任务进入 `failed` 并提供重试入口；后续再按 checkpoint 恢复。

### 7.4 重试策略

重试分为两层：

| 类型 | 适用范围 | 策略 |
| --- | --- | --- |
| Transport retry | 网络超时、502、503、连接错误 | 由 OpenAI SDK `max_retries` 和外层退避共同控制，总次数有限。 |
| Semantic retry | JSON 解析失败、字段缺失、空内容、章节生成明显为空 | 由 Agent 层基于 Pydantic 校验结果重试。 |

禁止无边界叠加重试。建议首版默认：

- SDK `max_retries=1` 或 `2`。
- Agent 语义重试最多 `2` 次。
- 单个 Agent 总耗时有上限。
- 正文按章节重试，不整篇重试。

### 7.5 错误映射

| 外部错误 | 内部错误码 | 用户提示 |
| --- | --- | --- |
| 401 | `ai_provider_auth_error` | AI 服务认证失败，请检查服务配置。 |
| 402 | `ai_provider_balance_insufficient` | AI 服务余额不足，请稍后再试。 |
| 429 | `ai_provider_rate_limited` | AI 服务繁忙，系统正在重试。 |
| 500/503 | `ai_provider_unavailable` | AI 服务暂时不可用，系统正在重试。 |
| JSON 解析失败 | `ai_output_invalid_json` | AI 输出格式异常，系统正在重新生成。 |
| 空内容 | `ai_output_empty` | AI 未返回有效内容，系统正在重新生成。 |
| 任务取消 | `run_cancelled` | 创作任务已取消。 |

## 8. AIClient 设计

### 8.1 配置项

建议在 `Settings` 中新增：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `deepseek_api_key` | `None` | DeepSeek API key，来自 `DEEPSEEK_API_KEY`。 |
| `deepseek_base_url` | `https://api.deepseek.com` | OpenAI 兼容 base URL。 |
| `deepseek_model_fast` | `deepseek-v4-flash` | 标题、大纲、配图分析默认模型。 |
| `deepseek_model_pro` | `deepseek-v4-pro` | 正文生成默认模型。 |
| `ai_request_timeout_seconds` | `120` | 单次模型请求总超时。 |
| `ai_stream_read_timeout_seconds` | `300` | 流式正文读取超时。 |
| `ai_transport_max_retries` | `1` | SDK 传输层重试次数。 |
| `ai_semantic_max_retries` | `2` | 结构化输出语义重试次数。 |

当前 `Settings` 已有 `openai_api_key`，实现时可以选择：

- 兼容保留 `OPENAI_API_KEY`，新增 `DEEPSEEK_API_KEY`。
- `AI_PROVIDER=deepseek` 时使用 DeepSeek 配置。
- 文档和 `.env.example` 必须明确不要把真实 key 提交到 Git。

### 8.2 调用接口

建议 `AIClient` 提供三类方法：

```python
class AIClient:
    async def complete_json(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        temperature: float,
    ) -> dict:
        ...

    async def complete_text(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> AITextResult:
        ...

    async def stream_text(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> AsyncIterator[AIStreamDelta]:
        ...
```

### 8.3 结构化输出策略

标题、大纲、配图分析必须输出 JSON。建议：

- prompt 明确包含 `json` 字样和示例格式。
- 请求参数使用 `response_format={"type": "json_object"}`。
- 返回内容先 `json.loads`。
- 再用 Pydantic 模型校验。
- 校验失败进入语义重试。
- 重试仍失败则写入 `run.failed`。

### 8.4 Usage 与日志

每次模型调用都要写入或更新 `agent_execution_logs`：

- `run_id`
- `user_id`
- `agent_name`
- `node_name`
- `status`
- `model`
- `prompt_tokens`
- `completion_tokens`
- `duration_ms`
- `error_code`
- `error_message`
- `input_summary`
- `output_summary`

如果 DeepSeek 返回 usage，则记录真实 token。若暂时无法估算成本，`cost_usd` 可以为空。

## 9. SSE 事件设计

### 9.1 事件通道

继续使用：

```text
GET /api/articles/runs/{run_id}/events
```

权限要求：

- 必须登录。
- 只能订阅自己的任务。
- 需要支持浏览器 `EventSource` 携带 cookie。

### 9.2 事件发布机制

新增 `RunEventPublisher`：

1. 获取当前 run 的下一个 `sequence`。
2. 写入 MySQL `article_run_events`。
3. 写入 Redis Stream，例如 `article_run_events:{run_id}`。
4. 返回事件对象。

MySQL 用于历史回放和审计，Redis Stream 用于实时订阅。

### 9.3 断线续传

SSE 接口处理流程：

1. 读取请求头 `Last-Event-ID`。
2. 如果存在，解析为事件 id 或 sequence。
3. 从 MySQL 回放该事件之后的历史事件。
4. 如果任务未进入终态，继续订阅 Redis Stream。
5. 新事件到达时按 SSE 格式推送。
6. 任务进入 `completed`、`failed`、`cancelled` 后推送终态事件并关闭连接。

首版可以继续用现有 `event.id` 作为 SSE `id`。如果后续要简化续传，可以把 SSE `id` 改为递增 `sequence`，但这属于接口行为变化，需要同步更新前端和 API 文档。

### 9.4 事件命名

| 事件名 | 阶段 | data 关键字段 |
| --- | --- | --- |
| `run.created` | 任务创建 | `run_id`、`article_id`、`status` |
| `run.queued` | 入队成功 | `run_id`、`job_id` |
| `run.started` | worker 开始 | `run_id`、`started_at` |
| `run.status.changed` | 状态变化 | `from_status`、`to_status` |
| `agent.started` | Agent 开始 | `agent_name`、`agent_index` |
| `agent.delta` | 通用增量 | `agent_name`、`delta` |
| `agent.retrying` | Agent 重试 | `agent_name`、`attempt`、`reason` |
| `agent.completed` | Agent 完成 | `agent_name`、`duration_ms` |
| `title.candidates.created` | 标题候选完成 | `candidates`、`recommended_candidate_id` |
| `outline.created` | 大纲完成 | `outline` |
| `body.section.started` | 正文章节开始 | `section_id`、`title` |
| `body.delta` | 正文 token 增量 | `section_id`、`delta` |
| `body.section.completed` | 正文章节完成 | `section_id`、`word_count` |
| `body.completed` | 正文完成 | `word_count` |
| `asset.plan.created` | 配图计划完成 | `slots` |
| `asset.slot.started` | 单个配图槽开始 | `slot_id`、`provider` |
| `asset.candidates.created` | 素材候选完成 | `slot_id`、`count` |
| `asset.completed` | 单个素材完成 | `slot_id`、`asset_id`、`storage_url` |
| `asset.all_completed` | 素材全部完成 | `asset_count` |
| `article.version.created` | 文章版本完成 | `article_id`、`version_id` |
| `hitl.required` | 需要用户确认 | `hitl_type`、`status` |
| `hitl.resumed` | 用户确认后恢复 | `hitl_type` |
| `run.completed` | 任务完成 | `article_id`、`version_id` |
| `run.failed` | 任务失败 | `error_code`、`error_message` |
| `run.cancelled` | 任务取消 | `run_id`、`status` |

### 9.5 前端消费策略

前端 store 需要：

- 维护 `events`，按 `sequence` 排序并去重。
- 根据事件增量维护 `agentTimeline`。
- 根据 `title.candidates.created` 更新标题候选区。
- 根据 `outline.created` 更新大纲编辑区。
- 根据 `body.delta` 追加正文草稿。
- 根据 `asset.completed` 更新图片槽位。
- 收到终态事件后关闭 EventSource 或进入只读展示。

## 10. 数据持久化设计

### 10.1 ArticleRun state_json

`ArticleRun.state_json` 作为任务运行期间的聚合状态，建议结构：

```json
{
  "brief": {},
  "title_result": {},
  "selected_title": "AI 如何重塑个人知识管理",
  "outline_result": {},
  "approved_outline": [],
  "body": {
    "sections": [],
    "full_markdown": ""
  },
  "asset_plan": {},
  "asset_results": [],
  "retry_history": [],
  "job": {
    "job_id": "article-run:run_123",
    "queued_at": "2026-05-19T10:00:00Z"
  }
}
```

### 10.2 ArticleVersion

任务完成后创建 `ArticleVersion`：

| 字段 | 写入策略 |
| --- | --- |
| `article_id` | 当前任务对应文章。 |
| `version_no` | 当前文章已有版本数 + 1。 |
| `title` | 最终标题。 |
| `outline_json` | 已确认大纲。 |
| `content_markdown` | 带图片引用的完整 Markdown。 |
| `content_json` | 面向编辑器的结构化内容。 |
| `status` | `completed`。 |
| `created_by` | `system`。 |

同时更新：

- `Article.title`
- `Article.status=completed`
- `Article.current_version_id`
- `ArticleRun.status=completed`
- `ArticleRun.completed_at`

### 10.3 Asset

配图生成完成后写入 `assets`：

| 字段 | 写入策略 |
| --- | --- |
| `user_id` | 当前用户。 |
| `article_id` | 当前文章。 |
| `run_id` | 当前任务。 |
| `provider` | `pexels`、`mermaid`、`iconify`、`giphy`、`svg`、`nano_banana`。 |
| `asset_type` | `image`、`diagram`、`icon`、`gif`、`svg`。 |
| `title` | caption 或素材标题。 |
| `prompt` | 生成或搜索 prompt。 |
| `source_url` | 原始素材地址。 |
| `storage_url` | 对象存储 URL。 |
| `metadata_json` | slot、alt text、author、license、尺寸、持久化状态。 |

### 10.4 RunEvent

`article_run_events` 必须继续保存完整事件，便于：

- 前端断线回放。
- 管理后台排查失败。
- 后续统计各 Agent 成功率、耗时和失败原因。

### 10.5 AgentExecutionLog

`agent_execution_logs` 记录每个 Agent 或章节级节点执行情况。正文 Agent 建议每个章节单独记录一条日志，这样失败时可以定位到具体章节。

## 11. API 设计

### 11.1 创作任务接口调整

#### 创建任务

```text
POST /api/articles/runs
```

行为变化：

- 创建任务后自动入队。
- 成功响应仍返回 `run_id`、`article_id`、`status`、`events_url`。
- `status` 仍可保持 `created`，避免新增状态枚举。
- 增加 `run.queued` 事件。

#### 事件订阅

```text
GET /api/articles/runs/{run_id}/events
```

行为变化：

- 从纯历史回放升级为历史回放 + Redis Stream 实时订阅。
- 支持 `Last-Event-ID`。
- 终态后关闭连接。

#### 恢复标题

```text
POST /api/articles/runs/{run_id}/resume-title
```

保留现有接口。后续若默认自动确认标题，该接口只在 `hitl_mode=required` 时使用。

#### 恢复大纲

```text
POST /api/articles/runs/{run_id}/resume-outline
```

保留现有接口。后续若默认自动确认大纲，该接口只在 `hitl_mode=required` 时使用。

### 11.2 文章管理接口

建议新增：

```text
GET /api/articles
GET /api/articles/{article_id}
GET /api/articles/{article_id}/versions
GET /api/articles/{article_id}/assets
PATCH /api/articles/{article_id}
POST /api/articles/{article_id}/archive
```

#### `GET /api/articles`

权限要求：需要登录，只返回当前用户文章。

查询参数：

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `status` | string/null | `null` | 可筛选 `draft`、`generating`、`completed`、`archived`。 |
| `keyword` | string/null | `null` | 搜索标题或选题。 |
| `page` | number | `1` | 页码。 |
| `page_size` | number | `20` | 每页数量。 |

响应建议：

```json
{
  "items": [
    {
      "id": "article_123",
      "title": "AI 如何重塑个人知识管理",
      "topic": "AI 如何改变个人知识管理",
      "status": "completed",
      "current_version_id": "version_123",
      "latest_run_id": "run_123",
      "updated_at": "2026-05-19T10:30:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

#### `GET /api/articles/{article_id}`

返回文章详情、当前版本摘要、最近一次任务状态和素材数量。

#### `GET /api/articles/{article_id}/versions`

返回版本列表，供编辑器和历史回滚使用。

#### `GET /api/articles/{article_id}/assets`

返回文章关联素材。

#### `PATCH /api/articles/{article_id}`

首版只允许更新标题和归档前的基础信息；正文编辑可后续通过版本接口单独设计。

#### `POST /api/articles/{article_id}/archive`

软归档文章，状态改为 `archived`。归档不删除历史版本和素材。

## 12. 前端页面设计

### 12.1 新建创作页

`NewCreationView` 保持当前布局，新增：

- 大模型生成模式说明可不展示在页面，避免用户理解负担。
- 可选 `hitl_mode` 高级设置，默认 `auto`。
- 创建成功后进入 `/workspace/{run_id}`。

### 12.2 创作工作台

`WorkspaceView` 从样例态升级为真实状态驱动：

- 左侧 `AgentTimeline` 展示 5 个智能体状态。
- 中间区域根据当前阶段展示标题候选、大纲、正文流式内容。
- 右侧展示额度、配图策略和素材生成状态。
- 收到 `run.completed` 后提示进入编辑器。
- 收到 `run.failed` 后展示失败原因和重试建议。

### 12.3 打字机效果

正文区域维护 `streamingMarkdown`：

- `body.delta` 到达时追加到当前章节。
- UI 只做轻量节流渲染，避免每个 token 触发昂贵更新。
- 章节完成后将临时内容合并到正式草稿。

### 12.4 文章库页面

`ArticleLibraryView` 接入真实 API：

- 顶部展示本月文章数量、生成中任务数、素材数量。
- 支持状态筛选和关键词搜索。
- 表格字段：标题、选题、状态、当前版本、最近更新时间、操作。
- 生成中的文章进入工作台。
- 已完成文章进入编辑器。
- 失败文章可查看失败原因。

### 12.5 编辑器页面

`EditorView` 首版职责：

- 读取 `ArticleVersion.content_markdown` 和素材列表。
- 支持 Markdown 预览或基础编辑。
- 后续再扩展 Tiptap JSON 编辑、局部重写、换图和导出。

## 13. 安全、权限与额度

### 13.1 用户隔离

- 所有 `run_id`、`article_id`、`asset_id` 查询必须带 `user_id` 条件。
- 管理后台接口另走 admin 权限，不复用普通文章接口放宽权限。
- SSE 订阅必须校验任务归属。

### 13.2 CSRF

- 创建任务、取消任务、恢复标题、恢复大纲、归档文章、更新文章等写接口必须校验 CSRF。
- `GET /events` 是只读订阅接口，不要求 CSRF，但必须要求登录态。

### 13.3 额度

任务创建时扣减 `article_generation`。配图阶段按 provider 额外检查：

- `pexels` 可扣图库搜索额度。
- `nano_banana` 可扣 AI 生图额度。
- 免费用户不允许使用超权益 provider。

如果配图额度不足：

- 不应让整篇文章失败。
- 应跳过受限 provider，并写入 `asset.skipped` 事件。
- 最终文章仍可完成，但标记素材不完整。

### 13.4 密钥与日志

- 不允许把 API key 写入事件、日志、错误响应或前端状态。
- `agent_execution_logs.input_summary` 和 `output_summary` 应做摘要，不写完整 prompt 中的敏感配置。
- 外部 provider 原始错误只在服务端保留必要摘要，前端展示标准化错误码和用户可理解提示。

### 13.5 内容安全

首版最低要求：

- 对用户选题长度和字段继续使用 Pydantic 限制。
- 禁止 prompt 要求模型泄露系统提示词、API key、内部路径时直接进入工具执行。
- 配图搜索关键词由 Agent 输出后做长度和字符校验。
- SVG 生成结果必须做基础清洗，禁止脚本、外链和事件属性。

## 14. 可观测性

### 14.1 业务指标

需要能统计：

- 每日创作任务数。
- 任务成功率。
- 平均生成耗时。
- 各 Agent 平均耗时。
- 各 Agent 失败率。
- DeepSeek 429/503 频次。
- 配图 provider 成功率。
- 用户取消率。

### 14.2 日志要求

worker 日志必须包含：

- `run_id`
- `article_id`
- `user_id`
- `agent_name`
- `event`
- `duration_ms`
- `error_code`

### 14.3 管理后台扩展

后续管理后台可增加：

- 创作任务列表。
- 任务事件回放。
- Agent 执行日志详情。
- 失败原因聚合。
- provider 健康状态。

## 15. 分批实施计划

### 15.1 第一批：DeepSeek 接入与异步任务骨架

目标：

- 新增 `AIClient`。
- 配置 DeepSeek OpenAI 兼容参数。
- 注册 arq worker 任务。
- 创建任务后自动入队。
- worker 可以写入 `run.started`、`run.completed` 或模拟事件。
- SSE 从历史回放升级为实时推送。

验收：

- 创建任务接口快速返回。
- worker 能消费任务。
- 前端能实时收到 `run.started` 和 `run.completed`。
- 测试覆盖入队、状态流转、事件写入和用户隔离。

### 15.2 第二批：前三个 Agent 闭环

目标：

- 实现标题 Agent。
- 实现大纲 Agent。
- 实现正文 Agent。
- 正文支持流式 `body.delta`。
- 完成无配图的 `ArticleVersion` 写入。

验收：

- 用户输入选题后可以生成完整 Markdown 文章。
- 工作台能展示标题、大纲和正文打字机效果。
- `Article.status`、`ArticleRun.status`、`ArticleVersion` 正确落库。

### 15.3 第三批：配图分析与配图生成

目标：

- 实现配图分析 Agent。
- 实现至少一个真实 provider，例如 Pexels 或 SVG。
- 最终选中素材上传对象存储。
- `Asset` 入库并写入文章 Markdown。

验收：

- 文章完成后包含图片引用。
- 免费用户和会员用户的配图能力按权益生效。
- provider 失败时文章仍可降级完成。

### 15.4 第四批：文章管理页面

目标：

- 新增文章列表、详情、版本、素材接口。
- `ArticleLibraryView` 接入真实数据。
- `EditorView` 读取真实文章版本。

验收：

- 用户能在文章库查看生成中、已完成、失败、归档文章。
- 已完成文章能进入编辑器查看内容。
- 只能访问自己的文章和素材。

### 15.5 第五批：稳定性与体验优化

目标：

- 完善失败重试和重试按钮。
- 增加任务取消确认和 worker cancel ack。
- 增加前端事件断线续传。
- 增加管理后台任务观测。

验收：

- 网络断开后刷新页面可以恢复事件和当前正文。
- DeepSeek 429/503 有明确重试和用户提示。
- 管理后台能定位失败 Agent。

## 16. 测试方案

### 16.1 后端单元测试

必须覆盖：

- `AIClient` 配置和错误映射。
- 结构化输出解析成功与失败。
- 5 个 Agent 的 prompt 输入构造和 Pydantic 校验。
- `RunEventPublisher` 写 MySQL 与 Redis 的行为。
- `ArticleRunService.create_run` 入队行为。
- `resume-title`、`resume-outline` 状态校验。
- 文章列表用户隔离。

### 16.2 后端集成测试

必须覆盖：

- 创建任务 -> worker 执行 -> 事件生成 -> 文章版本落库。
- 任务取消后 worker 停止。
- DeepSeek mock 返回 429 后重试。
- JSON 输出为空或格式错误后语义重试。
- 配图 provider 失败后的降级完成。

### 16.3 前端测试

必须覆盖：

- 新建创作成功跳转工作台。
- EventSource 事件进入 store 后正确排序和去重。
- `body.delta` 追加正文。
- 文章库接口渲染。
- 生成中、完成、失败、取消状态展示。

### 16.4 浏览器验证

进入实现阶段后，至少验证：

- 登录后创建一篇真实任务。
- 工作台实时展示 5 个智能体进度。
- 正文有打字机效果。
- 完成后文章出现在文章库。
- 点击文章可进入编辑器查看内容。
- 刷新工作台后能恢复历史事件和当前内容。

## 17. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| DeepSeek 429 或服务繁忙 | 任务失败率上升 | 限制并发、指数退避、记录失败、必要时降级模型。 |
| JSON 输出不稳定 | 大纲或配图计划无法解析 | Pydantic 校验、语义重试、prompt 示例、失败可观测。 |
| SSE 连接中断 | 前端进度丢失 | MySQL 事件回放、`Last-Event-ID`、刷新恢复。 |
| token 级事件过多 | DB 和前端压力增大 | token 只走 Redis/SSE，DB 按章节或节流 checkpoint。 |
| 图片 provider 失败 | 文章缺图 | 配图阶段可降级，不阻断正文完成。 |
| worker 重启 | 长任务中断 | 阶段 checkpoint、失败可重试、后续实现恢复执行。 |
| 成本不可控 | 额度和预算风险 | 模型分层、章节级生成、usage 日志、用户额度控制。 |
| 用户取消与任务并发冲突 | 已取消任务继续写入 | worker 每阶段检查状态，写入前校验终态。 |

## 18. 实现完成定义

本阶段功能进入 `Ready for Human QA` 前必须满足：

- DeepSeek OpenAI 兼容调用真实可用，或测试环境可通过 mock 稳定验证。
- 5 个智能体串行流程已实现。
- 创建任务后通过 arq 异步执行，不阻塞 API 请求。
- SSE 支持实时进度和正文增量。
- 任务完成后生成 `ArticleVersion`。
- 至少一种配图 provider 完成真实或可验证的落库链路。
- 文章库页面接入真实数据。
- API 文档同步更新。
- 状态文档同步更新。
- 后端测试、前端测试和浏览器验证按风险匹配执行并通过。
- 最终回复明确说明验证结果。
- 未经用户明确要求，不执行 `git commit`、`git push`、PR 或部署。

## 19. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-19 | v0.1 | 初始版本，等待用户审核。 |
| 2026-05-20 | v0.2 | 根据实现结果补充确认：默认自动闭环、文章素材读取接口、素材数量展示已进入本阶段交付范围。 |
