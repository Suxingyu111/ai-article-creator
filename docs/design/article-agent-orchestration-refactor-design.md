# 文章生成多智能体编排重构设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章生成 5 个主智能体拆分、创作流程编排器、SSE 流式事件上下文、并行配图生成、并发与事务边界
- 创建日期：2026-05-22
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-22 | Review | 基于当前 `ArticleCreationRunner`、`RunEventPublisher`、`VisualAssetOrchestrator` 和 5 个主智能体串行链路，形成多智能体编排重构正式设计方案。 |
| v0.2 | 2026-05-22 | Approved | 用户明确要求按当前设计方案实现全部功能，方案进入执行状态；实现范围包括 5 个独立 Agent、编排器、SSE 流封装、并行配图生成和相关文档同步。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经实现 AI 图文创作核心链路。用户创建文章任务后，后端会通过标题生成、大纲生成、正文创作、配图分析和配图生成 5 个主智能体完成整篇图文文章，并通过 `article_run_events` 和 SSE 向前端推送过程状态。

当前实现可以运行，但主要编排逻辑、智能体调用、状态流转、质量门、事件发布和最终版本创建集中在 `ArticleCreationRunner` 一个类中。随着文章风格、编辑智能、配图 provider、质量门、HITL 和管理端观测持续扩展，这个类会继续膨胀，后续替换单个智能体或调整执行顺序的成本会越来越高。

同时，配图生成当前按 slot 串行执行。Pexels、Mermaid、SVG、Iconify、Openverse、Giphy 等 provider 本质上大多是 I/O 密集型工作，如果每个配图槽位依次等待，会明显拉长整篇文章生成时间。

### 1.2 核心问题

| 问题 | 当前表现 | 影响 |
| --- | --- | --- |
| 智能体逻辑集中 | 5 个智能体的 prompt、fallback、schema 调用、日志记录都在 runner 中。 | 文件臃肿，维护成本高。 |
| 编排关系隐式 | 状态判断与阶段推进靠多个 `if run.status == ...` 串接。 | 很难一眼看出依赖关系、暂停点和恢复点。 |
| 替换能力弱 | 想替换某个 Agent 实现，需要在 runner 内部改动大段逻辑。 | 不利于 A/B 测试、模型切换和后续 LangGraph 迁移。 |
| 事件发布分散 | SSE 事件直接散落在 runner、agent logger、image orchestrator 和路由中。 | 事件命名、payload、顺序和错误处理难统一。 |
| 配图生成串行 | `VisualAssetOrchestrator.generate_assets()` 逐 slot 执行。 | 多图场景耗时长，provider 能力利用不足。 |
| 并发边界敏感 | SQLAlchemy `AsyncSession` 不能在并发 task 中共享。 | 如果简单使用 `gather()`，可能引入事务和连接问题。 |

### 1.3 设计目标

- 将 5 个主智能体拆分为独立 Agent 类，让每个 Agent 拥有清晰输入、输出、依赖和测试边界。
- 新增创作编排器，集中描述阶段顺序、HITL 暂停与恢复、状态流转、最终版本创建和失败收尾。
- 保留 `ArticleCreationRunner` 作为兼容外壳，避免一次性改动 worker、测试和调用入口。
- 封装流式事件上下文，统一管理 `article_run_events` 写入、SSE 帧格式、历史回放、follow 轮询和断线恢复。
- 引入并行配图生成机制，使用 `asyncio.Semaphore` 控制并发，提升多配图文章生成性能。
- 明确并发下的数据库事务边界，避免多个 task 共享同一个 `AsyncSession`。
- 保持现有 API、事件名、前端 EventSource 监听方式和主要测试契约兼容。

### 1.4 非目标

本轮重构不实现以下能力：

- 不直接把主创作流程迁移到 LangGraph。
- 不改变 `article_runs`、`article_run_events`、`articles`、`article_versions`、`assets` 的核心数据模型。
- 不新增完整可视化工作流编辑器。
- 不重写图片 provider 策略层，不改变现有 `ImageServiceStrategy` 的 provider 选择语义。
- 不改变会员权益、额度扣减和用户隔离规则。
- 不改变前端现有 SSE 事件消费协议，只做后端封装和兼容性增强。

## 2. 当前项目事实

### 2.1 当前主链路

当前文章生成主链路为：

```text
ArticleRunService
-> worker.generate_article_run
-> ArticleCreationRunner.run()
-> title_agent
-> outline_agent
-> body_agent
-> asset_analysis_agent
-> asset_generation_agent / VisualAssetOrchestrator
-> ArticleComposer
-> ArticleVersion
-> article_run_events / SSE
```

当前 `ArticleCreationRunner` 承担以下职责：

- 获取 `ArticleRun` 和 `Article`。
- 根据 `run.status` 决定从哪个阶段继续执行。
- 生成和检查标题、大纲、正文、配图计划。
- 解析正文语义块。
- 调用 `VisualAssetOrchestrator` 生成素材。
- 调用 `ArticleComposer` 插入配图。
- 创建 `ArticleVersion`。
- 写入 `run.state_json`、`run.status`、`run.completed_at`。
- 发布大量 `article_run_events`。
- 记录 `agent_execution_logs` 和 `state_json.agent_audit`。
- 处理异常并将任务标记为失败。

### 2.2 当前 5 个主智能体

| 智能体 | 当前实现位置 | 当前职责 |
| --- | --- | --- |
| `title_agent` | `ArticleCreationRunner._generate_title()` | 基于选题生成标题候选，输出 `TitleResult`。 |
| `outline_agent` | `ArticleCreationRunner._generate_outline()` | 基于确认标题生成结构化大纲，输出 `OutlineResult`。 |
| `body_agent` | `ArticleCreationRunner._generate_body()` | 按大纲流式生成正文，输出 `BodyResult`。 |
| `asset_analysis_agent` | `ArticleCreationRunner._plan_assets()` | 基于正文语义规划配图槽位，输出 `VisualAssetPlan`。 |
| `asset_generation_agent` | `ArticleCreationRunner._generate_assets()` | 调用素材编排器生成素材和正文插图位置。 |

### 2.3 当前 SSE 与事件链路

当前后端事件链路分为两部分：

- 生产侧：`RunEventPublisher.publish()` 写入 `article_run_events`。
- 消费侧：`GET /api/articles/runs/{run_id}/events` 使用 `StreamingResponse` 以 `text/event-stream` 返回事件。

现有实现已经具备几个必须保留的边界：

- SSE follow 模式不能持有 request-scoped DB session。
- 鉴权、历史快照读取和 follow 轮询都需要使用短会话。
- SSE 事件是 named events，前端需要继续使用 `addEventListener()` 监听具体事件名。
- `Last-Event-ID` 当前使用事件 `sequence`，断线重连时按 sequence 续传。

### 2.4 当前配图链路

当前配图链路为：

```text
AssetAnalysisAgent 规划 VisualAssetPlan
-> VisualAssetOrchestrator.generate_assets()
-> ImageServiceStrategy.decide()
-> provider.collect_candidates()
-> AssetSelector.rank_candidates()
-> VisualQualityGate / VisionQualityGate
-> provider.generate_payload()
-> AssetStorageService.store()
-> Asset 落库
-> AssetPlacementResult
```

当前 `generate_assets()` 会先构建一次 `ImageServiceContext`，再按 `asset_plan.slots[:max_asset_slots]` 顺序逐个生成素材。每个 slot 内部 fallback chain 必须串行，因为一个 slot 只应最终选中一个 provider，且每次 provider 失败后才进入下一层 fallback。

## 3. 外部依据与技术约束

### 3.1 FastAPI StreamingResponse

FastAPI 当前文档说明 `StreamingResponse` 可以接收 async generator 或普通 generator，并按 chunk 流式返回内容。对于长时间或无限流，生成器中必须有 `await` 取消点，否则客户端断开时任务可能无法及时取消。

本项目设计要求：

- SSE 继续使用 `StreamingResponse` 返回 `text/event-stream`。
- follow 循环必须保留 `await asyncio.sleep(...)` 或等效取消点。
- 取消连接时需要捕获 `asyncio.CancelledError` 并正常退出。
- 不让流式响应持有 request-scoped DB session。

### 3.2 SSE 标准格式

MDN 对 SSE 的要求包括：

- 服务端响应 MIME type 为 `text/event-stream`。
- 每条事件由文本字段组成，以空行分隔。
- `event` 字段表示 named event，浏览器通过 `addEventListener(eventName, handler)` 接收。
- `data` 字段承载事件数据。
- `id` 字段用于断线重连时的 `Last-Event-ID`。
- 以 `:` 开头的 comment 可作为 keep-alive 心跳。

本项目应保持当前格式：

```text
id: <sequence>
event: <event_name>
data: <json>

```

### 3.3 Python asyncio 并发控制

Python 官方文档说明：

- `asyncio.gather()` 可以并发运行多个 awaitable。
- `asyncio.TaskGroup` 在 Python 3.11+ 中提供更强的结构化并发保证。
- `asyncio.Semaphore` 通过内部计数器限制同时进入临界区的 task 数量，推荐用 `async with sem`。

本项目当前后端运行环境已经使用 Python 3.11+ 语法，因此并发配图可以优先使用 `asyncio.TaskGroup`，但为了最小改动和更直观的结果收集，也可以先使用 `gather(return_exceptions=True)` 配合 semaphore。最终实现需要以测试稳定性为准。

### 3.4 SQLAlchemy AsyncSession 并发边界

SQLAlchemy 官方文档明确说明：`AsyncSession` 是有状态事务对象，不能在多个并发 task 中共享。如果使用 `asyncio.gather()` 等并发 API，每个并发 task 应使用独立 `AsyncSession`，或者避免在并发 task 内执行共享 session 的数据库写入。

本项目设计约束：

- 并发 task 中不共享主流程 `AsyncSession` 执行数据库写入。
- slot 并发阶段只做 provider I/O、候选生成、payload 生成和文件/COS 存储等可并发工作。
- `Asset` 落库、会员用量扣减、`article_run_events` sequence 写入和最终结果归并保持串行。
- 如果后续必须在 slot task 内写数据库，每个 slot task 必须创建独立短会话，并设计幂等写入。

### 3.5 LangGraph 评估

LangGraph 的 `StateGraph` 模型适合“多个节点读取共享 state，并返回局部 state 更新”的多智能体工作流。它也天然支持后续图式编排、节点中断、恢复和可观测。

但当前项目已经有稳定的 `article_runs` 状态机、SSE 事件协议、HITL resume 接口和本地测试契约。本轮目标是降低复杂度和改动风险，因此不直接迁移到 LangGraph，而是先把 Agent 边界和编排边界抽清楚，为后续迁移保留接口空间。

## 4. 总体设计

### 4.1 架构原则

- Agent 只负责单一智能体执行，不直接控制全局状态流转。
- Orchestrator 负责流程推进、HITL 暂停和恢复、状态落库与最终结果归并。
- Event Context 负责事件发布语义，路由层不拼装复杂 SSE 逻辑。
- Runner 只作为兼容入口，逐步退化为薄封装。
- 配图 slot 层可以并发，单个 slot 的 fallback chain 仍保持串行。
- 并发阶段不共享 `AsyncSession` 做写操作。

### 4.2 目标模块结构

```text
backend/app/workflows/article_creation/
├── __init__.py
├── runner.py                    # 兼容外壳，保留 ArticleCreationRunner
├── orchestrator.py              # ArticleCreationOrchestrator
├── context.py                   # ArticleCreationContext / AgentRuntime
├── events.py                    # WorkflowEventContext / event helpers
├── state.py                     # 状态读取、state_json helper、阶段输入输出
├── prompts.py                   # prompt version/hash/schema message helper
├── fallbacks.py                 # 标题/大纲/正文/配图 fallback helper
├── agents/
│   ├── __init__.py
│   ├── base.py                  # ArticleAgent Protocol / AgentResult
│   ├── title.py                 # TitleAgent
│   ├── outline.py               # OutlineAgent
│   ├── body.py                  # BodyAgent
│   ├── asset_analysis.py        # AssetAnalysisAgent
│   └── asset_generation.py      # AssetGenerationAgent
└── streaming.py                 # RunEventStreamService / SSEEventFormatter
```

配图并发相关模块：

```text
backend/app/services/images/
├── orchestrator.py              # 保留对外 VisualAssetOrchestrator
├── parallel.py                  # ParallelAssetGenerator / SlotGenerationTask
└── ...
```

### 4.3 目标调用链

```text
worker.generate_article_run
-> ArticleCreationRunner.run(run_id)
-> ArticleCreationOrchestrator.run(run_id)
-> load run/article
-> ensure editorial context
-> TitleAgent.run()
-> HITL title gate
-> OutlineAgent.run()
-> HITL outline gate
-> BodyAgent.run()
-> AssetAnalysisAgent.run()
-> HITL asset plan gate
-> AssetGenerationAgent.run()
-> compose article
-> create ArticleVersion
-> mark completed
```

### 4.4 Mermaid 流程图

```mermaid
flowchart TD
    API["ArticleRunService 创建/恢复任务"] --> Worker["generate_article_run"]
    Worker --> Runner["ArticleCreationRunner 兼容入口"]
    Runner --> Orch["ArticleCreationOrchestrator"]
    Orch --> Ctx["ArticleCreationContext"]
    Ctx --> Events["WorkflowEventContext"]

    Orch --> Brief["EditorialPlanner 构建创作上下文"]
    Brief --> Title["TitleAgent"]
    Title --> TitleGate{"hitl_mode=required?"}
    TitleGate -- 是 --> WaitTitle["waiting_title"]
    TitleGate -- 否 --> Outline["OutlineAgent"]
    WaitTitle --> APIResumeTitle["resume-title"]
    APIResumeTitle --> Outline

    Outline --> OutlineGate{"hitl_mode=required?"}
    OutlineGate -- 是 --> WaitOutline["waiting_outline"]
    OutlineGate -- 否 --> Body["BodyAgent"]
    WaitOutline --> APIResumeOutline["resume-outline"]
    APIResumeOutline --> Body

    Body --> AssetAnalysis["AssetAnalysisAgent"]
    AssetAnalysis --> AssetPlanGate{"asset_plan_review?"}
    AssetPlanGate -- 是 --> WaitAssetPlan["waiting_asset_plan"]
    AssetPlanGate -- 否 --> AssetGeneration["AssetGenerationAgent"]
    WaitAssetPlan --> APIResumeAsset["resume-asset-plan"]
    APIResumeAsset --> AssetGeneration

    AssetGeneration --> Parallel["ParallelAssetGenerator + Semaphore"]
    Parallel --> Compose["ArticleComposer"]
    Compose --> Version["ArticleVersion"]
    Version --> Done["run.completed"]

    Events --> DBEvents["article_run_events"]
    DBEvents --> SSE["RunEventStreamService"]
    SSE --> Frontend["EventSource named events"]
```

## 5. Agent 设计

### 5.1 Agent 基础接口

新增 `ArticleAgent` 协议：

```python
class ArticleAgent(Protocol):
    name: str
    node_name: str

    async def run(
        self,
        ctx: ArticleCreationContext,
        input_data: AgentInput,
    ) -> AgentOutput:
        ...
```

实际实现可以用更具体的输入输出类型，避免所有 Agent 都退化为 `dict`：

| Agent | 输入类型 | 输出类型 |
| --- | --- | --- |
| `TitleAgent` | `TitleAgentInput` | `TitleResult` |
| `OutlineAgent` | `OutlineAgentInput` | `OutlineResult` |
| `BodyAgent` | `BodyAgentInput` | `BodyResult` |
| `AssetAnalysisAgent` | `AssetAnalysisAgentInput` | `VisualAssetPlan` |
| `AssetGenerationAgent` | `AssetGenerationAgentInput` | `AssetGenerationResult` |

`AgentOutput` 不直接写入 `run.state_json`。是否写入、写在哪里、是否推进状态，由 orchestrator 决定。

### 5.2 Agent 通用能力

每个 Agent 通过 `ArticleCreationContext` 获取通用能力：

- `settings`
- `ai_client`
- `agent_logger`
- `events`
- `style_resolver`
- `schema_json_client`
- `prompt_version_resolver`
- `repair_policy`
- 质量门服务

Agent 内部允许做以下事情：

- 构造 prompt。
- 调用 `AIClient.complete_json()` 或 `AIClient.stream_text()`。
- 调用对应质量门。
- 生成 fallback。
- 设置 `AgentExecution` 的 output summary。
- 发布与自身强相关的细粒度事件，例如 `body.delta`、`body.section.started`。

Agent 内部不允许做以下事情：

- 修改 `run.status`。
- 创建 `ArticleVersion`。
- 决定 HITL 是否暂停。
- 直接提交主事务。
- 直接处理全局失败状态。

### 5.3 TitleAgent

职责：

- 解析用户选题、读者、语气和文章风格。
- 构造标题生成 prompt。
- 调用结构化 JSON 输出，目标 schema 为 `TitleResult`。
- 在模型不可用或返回不合规时使用 fallback。
- 调用 `TitleQualityGate`。
- 返回标题候选和质量报告。

输入：

- `topic`
- `audience`
- `tone`
- `ResolvedArticleStyle`
- `EditorialBrief`

输出：

- `TitleResult`
- `BodyQualityReport` 类型不参与此阶段；标题质量报告继续使用现有 title quality schema。

事件：

- `agent.started`
- `title.candidates.created`
- `editorial.title.checked`
- `agent.completed`

### 5.4 OutlineAgent

职责：

- 基于确认标题生成结构化大纲。
- 输出章节目标、关键点、预期字数、配图提示、节奏和读者情绪。
- 调用 `OutlineQualityGate`。
- 返回大纲结果和质量报告。

输入：

- `selected_title`
- `topic`
- `expected_length`
- `EditorialBrief`
- `ReaderJourneyPlan`
- `ResolvedArticleStyle`

输出：

- `OutlineResult`
- `OutlineQualityReport`

事件：

- `outline.created`
- `editorial.outline.checked`

### 5.5 BodyAgent

职责：

- 基于确认大纲按章节流式生成正文。
- 将正文 token 或片段通过事件推送。
- 生成 `BodyResult`。
- 调用正文质量门和 claim ledger。
- 输出正文语义块由 orchestrator 或 BodyAgent 根据边界决定。本方案建议 BodyAgent 负责生成正文，orchestrator 负责调用 `MarkdownSemanticParser`，因为语义块是后续配图阶段输入。

输入：

- `selected_title`
- `OutlineResult`
- `EditorialBrief`
- `ReaderJourneyPlan`
- `ResolvedArticleStyle`

输出：

- `BodyResult`
- `BodyQualityReport`
- `ClaimLedger`

事件：

- `body.section.started`
- `body.delta`
- `body.section.completed`
- `body.completed`
- `editorial.body.section.checked`
- `editorial.claims.created`
- `editorial.claims.checked`

### 5.6 AssetAnalysisAgent

职责：

- 基于正文、大纲和语义 block 规划配图槽位。
- 生成 `VisualAssetPlan`。
- 归一化 provider preference。
- 补齐 preferred provider coverage。
- 调用视觉叙事质量门。

输入：

- `selected_title`
- `OutlineResult`
- `BodyResult`
- `list[MarkdownSemanticBlock]`
- `preferred_providers`
- `max_asset_slots`
- `ResolvedArticleStyle`

输出：

- `VisualAssetPlan`
- `VisualNarrativeReport`

事件：

- `asset.semantic_blocks.created`
- `asset.plan.created`
- `editorial.visual.plan.checked`

### 5.7 AssetGenerationAgent

职责：

- 接收已批准的 `VisualAssetPlan`。
- 调用 `VisualAssetOrchestrator.generate_assets()`。
- 返回素材结果和插入位置。
- 记录 `asset_generation_agent` 的执行日志。

输入：

- `Article`
- `ArticleRun`
- `VisualAssetPlan`

输出：

```python
class AssetGenerationResult(BaseModel):
    asset_results: list[dict[str, Any]]
    placements: list[AssetPlacementResult]
```

事件：

- `asset.slot.started`
- `asset.strategy.decided`
- `asset.provider.started`
- `asset.candidates.created`
- `asset.candidates.scored`
- `asset.quality.checked`
- `asset.vision.checked`
- `asset.completed`
- `asset.placement.completed`
- `asset.all_completed`

### 5.8 Agent 注册

新增 `ArticleAgentRegistry`：

```python
class ArticleAgentRegistry:
    def __init__(self, agents: Iterable[ArticleAgent]) -> None: ...
    def get(self, name: str) -> ArticleAgent: ...
```

默认注册顺序：

```text
title_agent
outline_agent
body_agent
asset_analysis_agent
asset_generation_agent
```

编排器不直接 `TitleAgent()` 写死在方法里，而是通过 registry 获取。这样后续可以做：

- 新版标题 Agent A/B 测试。
- 某个 Agent 切换模型。
- 插入新的质量检查 Agent。
- 后续迁移 LangGraph 时复用 Agent 实现。

## 6. 编排器设计

### 6.1 ArticleCreationOrchestrator 职责

`ArticleCreationOrchestrator` 是新的主流程控制器，负责：

- 加载 `ArticleRun` 和 `Article`。
- 判断终态任务是否直接返回。
- 构建 `ArticleCreationContext`。
- 确保 style context、editorial brief、reader journey。
- 按状态执行对应阶段。
- 处理 HITL 暂停和恢复。
- 写入 `run.state_json`。
- 创建最终文章版本。
- 标记任务完成或失败。
- 做全局异常处理。

### 6.2 状态推进规则

| 当前状态 | 编排器动作 | 下一状态 |
| --- | --- | --- |
| `created` | 执行标题阶段。 | `running` 或 `waiting_title` |
| `running` | 执行大纲阶段。 | `generating_body` 或 `waiting_outline` |
| `generating_body` | 执行正文和配图规划阶段。 | `generating_assets` 或 `waiting_asset_plan` |
| `generating_assets` | 执行配图生成、文章组装和版本创建。 | `completed` |
| `waiting_title` | 不主动执行，等待 `resume-title`。 | 恢复后为 `running` |
| `waiting_outline` | 不主动执行，等待 `resume-outline`。 | 恢复后为 `generating_body` |
| `waiting_asset_plan` | 不主动执行，等待 `resume-asset-plan`。 | 恢复后为 `generating_assets` |
| `completed` / `failed` / `cancelled` | 直接返回。 | 不变 |

### 6.3 Orchestrator 伪代码

```python
async def run(self, run_id: str) -> None:
    run = await self.repository.get_run(run_id)
    if run.status in TERMINAL_STATUSES:
        return
    article = await self.repository.get_article(run.article_id)
    ctx = self.context_factory.create(run=run, article=article)

    try:
        if run.status == "created":
            await self.run_title_phase(ctx)
        if run.status == "running":
            await self.run_outline_phase(ctx)
        if run.status == "generating_body":
            await self.run_body_and_asset_plan_phase(ctx)
        if run.status == "generating_assets":
            await self.run_asset_generation_phase(ctx)
    except Exception as exc:
        await self.handle_failure(run_id=run_id, error=exc)
        raise
```

### 6.4 HITL 边界

HITL 决策继续由编排器控制：

- `TitleAgent` 只返回标题候选。
- 编排器根据 `_hitl_mode(run)` 判断是否进入 `waiting_title`。
- `OutlineAgent` 只返回大纲。
- 编排器根据 `_hitl_mode(run)` 判断是否进入 `waiting_outline`。
- `AssetAnalysisAgent` 只返回配图方案。
- 编排器根据 `_asset_plan_review_required(run)` 判断是否进入 `waiting_asset_plan`。

这样可以保证 Agent 可单测，也能复用在 `auto` 或 `required` 模式中。

### 6.5 与 ArticleCreationRunner 的兼容

`ArticleCreationRunner` 首轮不删除，改成薄封装：

```python
class ArticleCreationRunner:
    def __init__(..., session, settings, log_sessionmaker=None):
        self.orchestrator = ArticleCreationOrchestrator(...)

    async def run(self, run_id: str) -> None:
        await self.orchestrator.run(run_id)
```

保留该类的原因：

- `backend/app/workers/article_generation.py` 当前直接 import 它。
- 现有测试大量使用 `ArticleCreationRunner`。
- 避免一次性修改外部调用点。
- 后续确认稳定后，再决定是否逐步迁移到 `ArticleCreationOrchestrator` 直连。

## 7. 流处理上下文设计

### 7.1 WorkflowEventContext

新增 `WorkflowEventContext`，统一封装生产侧事件发布：

```python
class WorkflowEventContext:
    async def publish(self, event: str, data: dict[str, Any]) -> RunEvent: ...
    async def status_changed(self, from_status: str, to_status: str) -> None: ...
    async def agent_started(self, agent_name: str, log_id: str) -> None: ...
    async def agent_completed(self, agent_name: str, log_id: str, duration_ms: int) -> None: ...
    async def agent_failed(...) -> None: ...
    async def body_delta(self, section_id: str, delta: str) -> None: ...
```

封装目标：

- 保持事件名集中管理。
- 统一 `run_id`、`agent_index`、`status`、`duration_ms` 等公共字段。
- 降低每个 Agent 手写 payload 的重复度。
- 便于后续加入 Redis Stream、OpenTelemetry 或事件 schema 校验。

### 7.2 RunEventStreamService

新增 `RunEventStreamService`，从路由层移走 SSE 细节：

```python
class RunEventStreamService:
    async def authenticate(self, request: Request) -> CurrentUser: ...
    async def load_snapshot(self, run_id: str, current_user: CurrentUser) -> list[RunEventRead]: ...
    async def follow(
        self,
        run_id: str,
        current_user: CurrentUser,
        last_sequence: int,
    ) -> AsyncIterator[RunEventRead | SSEHeartbeat]:
        ...
    async def stream(...) -> AsyncIterator[str]:
        ...
```

路由层目标形态：

```python
@router.get("/{run_id}/events")
async def stream_article_run_events(...) -> StreamingResponse:
    stream = RunEventStreamService(...).stream(...)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
```

### 7.3 SSEEventFormatter

新增 `SSEEventFormatter`：

```python
class SSEEventFormatter:
    def event(self, event: RunEventRead) -> str: ...
    def heartbeat(self) -> str: ...
    def retry(self, milliseconds: int) -> str: ...
```

格式要求：

- `id` 使用 `event.sequence`，兼容当前 `Last-Event-ID` 逻辑。
- `event` 使用数据库事件名。
- `data` 使用 UTF-8 JSON，保留 `ensure_ascii=False`。
- heartbeat 使用 `: keep-alive\n\n`，不触发前端业务事件。

### 7.4 事件 schema 管理

本轮不强制新增完整事件 schema 文件，但建议在 `WorkflowEventContext` 中收敛事件常量：

```python
class ArticleRunEventName(StrEnum):
    run_started = "run.started"
    run_completed = "run.completed"
    agent_started = "agent.started"
    agent_completed = "agent.completed"
    body_delta = "body.delta"
    asset_completed = "asset.completed"
```

后续如果接口文档需要生成 TypeScript 类型，可以从这些常量派生。

## 8. 并行配图生成设计

### 8.1 并发原则

并行配图只在“多个 slot 之间”发生：

- slot A 和 slot B 可以并行执行 provider I/O。
- slot 内部 provider fallback chain 必须串行。
- DB 写入和事件 sequence 写入保持串行归并。
- `used_source_urls` 去重必须有并发保护。
- 会员用量扣减必须串行或具备幂等 key。

### 8.2 新增配置

新增配置项：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `ASSET_GENERATION_MAX_CONCURRENCY` | `3` | 单篇文章配图 slot 最大并发数。设置为 `1` 时退回串行行为。 |
| `ASSET_SLOT_FAILURE_POLICY` | `skip_and_continue` | 单个配图槽失败后的处理策略。首期只实现 `skip_and_continue`。 |

配置设计原则：

- 默认值保守，避免对第三方 provider 和本地资源造成突发压力。
- 本地测试可以设为 `1` 验证兼容，也可以设为 `3` 验证性能。
- VIP 与普通用户的 slot 数仍由既有 `MAX_ASSET_SLOTS_PER_ARTICLE` 和会员策略控制，本配置只控制并发。

### 8.3 ParallelAssetGenerator

新增 `ParallelAssetGenerator`：

```python
class ParallelAssetGenerator:
    def __init__(
        self,
        *,
        strategy: ImageServiceStrategy,
        registry: ImageServiceRegistry,
        selector: AssetSelector,
        quality_gate: VisualQualityGate,
        vision_gate: VisionQualityGate,
        storage: AssetStorageService,
        semaphore: asyncio.Semaphore,
    ) -> None: ...

    async def generate_slot_payloads(
        self,
        *,
        run_snapshot: RunSnapshot,
        article_snapshot: ArticleSnapshot,
        slots: list[VisualSlotPlan],
        context: ImageServiceContext,
    ) -> list[SlotGenerationOutcome]:
        ...
```

`SlotGenerationOutcome` 不直接包含 ORM model，而是包含可串行落库的数据：

```python
class SlotGenerationOutcome(BaseModel):
    slot_index: int
    slot_id: str
    ok: bool
    result_payload: GeneratedAssetForPersistence | None
    placement_payload: AssetPlacementDraft | None
    source_url: str | None
    events: list[DeferredRunEvent]
    error_code: str | None = None
    error_message: str | None = None
```

### 8.4 并发执行流程

```text
1. VisualAssetOrchestrator 读取 context、entitlements、quota_snapshot。
2. 截取 slots[:max_asset_slots]。
3. 为每个 slot 创建 task。
4. 每个 task 进入 semaphore。
5. task 内串行执行 provider fallback chain。
6. task 只返回 outcome，不写共享 session。
7. 主协程按 slot_index 排序 outcome。
8. 主协程串行落库 Asset、扣减用量、发布事件。
9. 聚合 results 和 placements。
10. 发布 asset.all_completed。
```

### 8.5 used_source_urls 去重

当前 `AssetSelector.rank_candidates()` 会使用 `used_source_urls` 做重复惩罚。并发后不能直接让多个 task 同时读写同一个 set。

推荐策略：

```python
used_source_urls: set[str] = set()
source_lock = asyncio.Lock()

async with source_lock:
    ranked = selector.rank_candidates(
        slot=active_slot,
        candidates=candidates,
        used_source_urls=used_source_urls,
    )
    selected = ranked[0]
    if selected.candidate.source_url:
        used_source_urls.add(selected.candidate.source_url)
```

这种设计会让“候选评分和来源占用”短暂串行，但 provider I/O、下载、生成和存储仍然并发，收益仍然明显。

### 8.6 DB 与事件归并

并发 task 不直接调用以下行为：

- `self.session.add(Asset)`
- `await self.session.flush()`
- `MembershipPolicyService.consume_or_record_usage()`
- `RunEventPublisher.publish()`

这些行为由主协程按 slot 原始顺序串行执行。这样可以保证：

- `article_run_events.sequence` 稳定递增。
- `Asset` 落库和会员用量扣减在同一主事务边界下可控。
- 失败 slot 不影响成功 slot。
- 测试中事件顺序更可预测。

### 8.7 失败策略

首期采用 `skip_and_continue`：

- 单个 slot 所有 provider fallback 都失败时，记录 `asset.slot.failed`。
- 继续处理其他 slot。
- 最终 `asset.all_completed` 包含 `asset_count` 和 `skipped_count`。
- 如果没有任何素材成功，文章仍可生成纯文本版本，但 `final_editorial_quality_report` 需要记录图片缺失风险。

后续可以扩展：

- `fail_fast`：任一 slot 失败则整篇任务失败。
- `require_min_assets`：低于最小素材数则失败或进入人工处理。
- `retry_failed_slots`：只重试失败 slot。

## 9. 数据、接口与事件影响

### 9.1 数据库影响

首期不需要新增数据库表。

可能新增字段或 metadata：

- `assets.metadata_json.parallel_generation`
  - `slot_index`
  - `concurrency_limit`
  - `started_at`
  - `finished_at`
  - `duration_ms`
- `article_runs.state_json.asset_parallel_summary`
  - `concurrency_limit`
  - `slot_count`
  - `success_count`
  - `failed_count`
  - `duration_ms`

这些字段放在 JSON 中，避免本轮引入迁移。

### 9.2 API 影响

现有接口路径不变：

- `POST /api/articles/runs`
- `GET /api/articles/runs/{run_id}`
- `GET /api/articles/runs/{run_id}/events`
- `POST /api/articles/runs/{run_id}/resume-title`
- `POST /api/articles/runs/{run_id}/resume-outline`
- `POST /api/articles/runs/{run_id}/resume-asset-plan`

如果实现新增事件字段、配置项或响应中的 metadata 字段，需要同步更新 `docs/api/ai-core-creation-api.md`。

### 9.3 SSE 事件影响

保持已有事件名兼容。

可新增事件：

| 事件名 | 说明 |
| --- | --- |
| `asset.slot.failed` | 单个配图槽位所有 provider 均失败。 |
| `asset.parallel.started` | 并行配图批次开始。 |
| `asset.parallel.completed` | 并行配图批次完成。 |

为了兼容前端，新增事件只作为增强信息，不能替代已有：

- `asset.slot.started`
- `asset.completed`
- `asset.placement.completed`
- `asset.all_completed`

### 9.4 前端影响

前端首期无需强制改动。

如果后续展示并发配图细节，可以在 `AgentTimeline` 或素材面板中显示：

- 配图并发批次耗时。
- 每个 slot 的 provider fallback。
- 失败 slot 的原因。
- `asset_parallel_summary`。

## 10. 迁移计划

### 10.1 第一阶段：事件流封装

目标：

- 新增 `WorkflowEventContext`。
- 新增 `RunEventStreamService` 和 `SSEEventFormatter`。
- 路由层只保留依赖注入和 `StreamingResponse` 返回。
- 现有 SSE 行为不变。

验收：

- `GET /events` 历史回放仍返回相同 SSE 帧。
- `follow=true` 仍能持续读取新事件。
- `Last-Event-ID` 续传仍生效。
- 取消 EventSource 不导致 DB session 生命周期问题。

### 10.2 第二阶段：Agent 类拆分

目标：

- 新增 `agents/base.py`。
- 抽出 `TitleAgent`、`OutlineAgent`、`BodyAgent`、`AssetAnalysisAgent`、`AssetGenerationAgent`。
- 保留现有 prompt、fallback、schema 和事件语义。
- 将 `ArticleCreationRunner` 中对应方法迁移到 Agent 内。

验收：

- 每个 Agent 有独立单元测试。
- 原有 `test_article_generation_workflow.py` 仍通过。
- 5 条 `agent_execution_logs` 的 `agent_name`、状态和顺序不变。

### 10.3 第三阶段：编排器接管流程

目标：

- 新增 `ArticleCreationOrchestrator`。
- `ArticleCreationRunner` 退化为薄封装。
- 状态流转、HITL 决策、最终版本创建、失败处理由 orchestrator 管理。

验收：

- auto 模式完整生成文章。
- required 模式仍能在标题和大纲暂停。
- asset plan review 仍能暂停和恢复。
- 失败时 `run.failed`、`agent.failed`、`error_code` 和 `error_message` 正确写入。

### 10.4 第四阶段：并行配图生成

目标：

- 新增 `ASSET_GENERATION_MAX_CONCURRENCY`。
- 新增 `ParallelAssetGenerator`。
- 改造 `VisualAssetOrchestrator.generate_assets()`，slot 层并发，落库串行归并。
- 默认并发为 3，测试中可设为 1 或 2。

验收：

- 并发上限不超过配置。
- 多 slot 生成耗时低于串行基线。
- 单 slot 失败不影响其他 slot。
- 事件最终顺序稳定。
- 不出现 `AsyncSession` 并发共享问题。

## 11. 测试方案

### 11.1 单元测试

新增或调整：

- `test_title_agent.py`
- `test_outline_agent.py`
- `test_body_agent.py`
- `test_asset_analysis_agent.py`
- `test_asset_generation_agent.py`
- `test_article_creation_orchestrator.py`
- `test_run_event_stream_service.py`
- `test_parallel_asset_generator.py`

重点覆盖：

- Agent 输入输出 schema。
- fallback 行为。
- prompt version 和 prompt hash。
- agent execution log 状态。
- HITL 暂停点。
- SSE 帧格式。
- 并发配图 semaphore 上限。
- slot 失败策略。

### 11.2 集成测试

继续保留并扩展现有测试：

- `test_article_generation_workflow.py`
- `test_multi_source_image_services.py`
- `test_image_source_optimization.py`
- `test_article_runs.py`

重点断言：

- `run.completed` 仍是成功任务最后事件。
- `agent_logs` 仍包含 5 个主智能体。
- `asset_results` 和 `asset_placements` 仍写入 `state_json`。
- 图片仍按正文段落锚点插入。
- `Asset` 落库数量与成功 slot 数一致。

### 11.3 性能验证

设计一个 mock provider 慢调用测试：

- 构造 6 个 slot。
- 每个 slot 模拟 0.2 秒 provider I/O。
- `ASSET_GENERATION_MAX_CONCURRENCY=1` 时耗时约 1.2 秒。
- `ASSET_GENERATION_MAX_CONCURRENCY=3` 时耗时应接近 0.4 到 0.6 秒。

该测试不要求严格秒级断言，但应能证明并发路径生效。

### 11.4 浏览器验收

本地浏览器验收建议使用：

```text
ARTICLE_GENERATION_DISPATCH_MODE=local
ASSET_PROVIDER_MOCK_MODE=true
ASSET_GENERATION_MAX_CONCURRENCY=3
MAX_ASSET_SLOTS_PER_ARTICLE=6
```

验收路径：

1. 注册或登录用户。
2. 新建文章任务。
3. 等待 5 个智能体完成。
4. 检查工作台时间线和配图事件。
5. 进入编辑器检查正文图片插入位置。
6. 查询 `GET /api/articles/runs/{run_id}/agent-logs`。
7. 查询文章素材列表，确认 provider、metadata 和 storage_url。

## 12. 风险与应对

### 12.1 事件顺序变化

风险：并行配图后，provider 事件可能自然交错，前端如果隐含依赖严格顺序可能展示异常。

应对：

- 首期 DB 落库和最终事件归并按 slot 顺序串行。
- 保留已有关键事件名。
- 新增并行事件只做增强，不替代旧事件。

### 12.2 AsyncSession 并发问题

风险：并发 task 中误用共享 `AsyncSession`，导致事务状态错乱或连接异常。

应对：

- 并发 task 不接收主 session。
- 并发 task 只返回可持久化 payload。
- DB 写入集中在主协程串行执行。
- 添加测试验证并发路径不调用共享 session 写操作。

### 12.3 Provider 限流

风险：并发请求增加第三方 provider 限流概率。

应对：

- 默认并发限制为 3。
- 后续增加 per-provider semaphore。
- 对图库、AI 生图、图表渲染分别设置 provider group 限流。

### 12.4 重构范围过大

风险：一次性迁移 runner、Agent、SSE 和并发配图可能引入回归。

应对：

- 按四阶段实施。
- 每阶段保持测试通过。
- `ArticleCreationRunner` 作为兼容层保留。
- 并行配图配置可设为 1 回退串行行为。

### 12.5 Agent 过度抽象

风险：过早设计复杂通用 Agent 框架，反而增加理解成本。

应对：

- 只抽 5 个已有主 Agent。
- Agent 接口保持轻量。
- 不引入动态 DAG、可视化编排或插件化加载。
- 后续确有多个版本和 A/B 测试需求时再扩展 registry。

## 13. 实施完成定义

本重构进入 `Ready for Human QA` 需要满足：

- `ArticleCreationRunner` 仍可作为 worker 入口运行。
- 5 个主智能体已拆分为独立 Agent 类。
- `ArticleCreationOrchestrator` 接管状态流转和 HITL 控制。
- `RunEventStreamService` 接管 SSE 流式输出逻辑。
- `WorkflowEventContext` 接管主流程事件发布。
- 并行配图通过 `ASSET_GENERATION_MAX_CONCURRENCY` 控制。
- 串行配置 `ASSET_GENERATION_MAX_CONCURRENCY=1` 可稳定回退。
- 相关后端测试通过。
- 如果 API 文档或状态文档被触发，已同步更新。
- 最终回复明确说明验证命令和结果。
- 未自动执行 `git commit`、`git push`、PR 或部署。

进入 `Accepted` 还需要用户完成人工浏览器测试并确认通过。

## 14. 后续迭代

### 14.1 LangGraph 迁移预留

当 Agent 边界稳定后，可以把 `ArticleCreationOrchestrator` 迁移为 LangGraph `StateGraph`：

- 每个 Agent 类作为一个节点实现。
- `ArticleCreationContext` 对应 graph state。
- HITL 暂停映射为 interrupt。
- `article_run_events` 继续作为业务事件源。

本轮不直接迁移，是为了避免同时改变执行框架和业务边界。

### 14.2 Provider 级并发限制

后续可以增加：

- `PEXELS_MAX_CONCURRENCY`
- `OPENVERSE_MAX_CONCURRENCY`
- `MERMAID_MAX_CONCURRENCY`
- `AI_IMAGE_MAX_CONCURRENCY`
- `MEME_PROVIDER_MAX_CONCURRENCY`

并在 `ParallelAssetGenerator` 中按 provider group 分别限流。

### 14.3 事件 schema 与前端类型生成

后续可以将 `ArticleRunEventName` 和 payload schema 标准化，生成前端 TypeScript 类型，减少前后端事件字段漂移。

### 14.4 Agent 版本治理

后续可以为每个 Agent 增加：

- 独立 prompt version。
- 独立模型策略。
- 独立 retry 策略。
- A/B 测试配置。
- 质量门阈值配置。

## 15. 参考资料

- FastAPI `StreamingResponse` 文档：https://fastapi.tiangolo.com/advanced/custom-response/
- FastAPI dependencies 与 `StreamingResponse` 生命周期说明：https://fastapi.tiangolo.com/advanced/advanced-dependencies/
- MDN Server-Sent Events 使用说明：https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
- Python `asyncio` coroutines、tasks、`gather()` 与 `TaskGroup` 文档：https://docs.python.org/3.12/library/asyncio-task.html
- Python `asyncio.Semaphore` 文档：https://docs.python.org/3.12/library/asyncio-sync.html
- SQLAlchemy AsyncIO 与 `AsyncSession` 并发说明：https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- LangGraph `StateGraph` 参考：https://langchain-ai.github.io/langgraphjs/reference/classes/langgraph.StateGraph.html
