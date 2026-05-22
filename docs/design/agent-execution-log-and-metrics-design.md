# 智能体执行日志与耗时统计设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：智能体执行日志表、执行上下文自动记录、任务级日志查询、管理端耗时统计、Redis 统计缓存
- 创建日期：2026-05-22
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-22 | Review | 基于当前 5 个智能体串行创作链路和已有 `agent_execution_logs` 表，形成智能体执行日志与耗时统计正式设计方案。 |
| v0.2 | 2026-05-22 | Approved | 用户明确要求按当前设计方案开发实现全部功能，设计进入执行状态；实现范围覆盖日志表增量迁移、上下文管理器、任务日志查询、管理员统计、Redis 缓存、前端展示、接口文档和状态文档同步。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经完成 AI 图文创作核心链路。用户提交选题后，系统通过 5 个智能体串行完成标题生成、大纲生成、正文创作、配图分析和配图生成，并通过 SSE 向前端展示执行进度。

生产环境中，智能体链路涉及多次大模型调用、结构化 JSON 校验、流式正文生成、多 provider 图片编排、素材下载和质量门判断。任何一个阶段变慢或失败，都会影响用户对整次创作任务的感知。如果没有结构化执行日志，排查问题只能依赖零散应用日志和用户反馈，无法稳定回答以下问题：

- 每个智能体分别执行了多久。
- 哪个智能体最容易成为性能瓶颈。
- 哪个智能体失败了，失败原因是什么。
- 单个任务的 5 个智能体是否全部完成。
- 管理后台如何统计整体成功率、失败率、平均耗时和成本。

因此，本方案在现有 `ArticleCreationRunner` 和 `agent_execution_logs` 基础上，补齐一次智能体执行一条日志、上下文管理器自动收尾、任务级查询和管理端聚合统计能力。

### 1.2 核心目标

- 将智能体日志收敛为“一次智能体执行一条记录”，记录开始时间、结束时间、耗时、状态、输入、输出、模型、错误和成本信息。
- 提供统一异步上下文管理器，自动记录 `RUNNING`、`SUCCESS`、`FAILED`，减少各智能体手写日志逻辑。
- 失败日志不被主流程 rollback 吞掉，保证失败排障数据可靠落库。
- 提供按任务查询智能体日志的接口，供工作台、任务详情或后台排障使用。
- 提供管理端智能体耗时统计接口，支持按时间窗口和智能体名称聚合成功率、失败率、平均耗时、最大耗时和成本。
- 对统计接口采用 Redis cache-aside 缓存，降低聚合查询对主库的压力。
- 明确日志脱敏、字段截断和权限边界，避免把敏感信息、完整正文或大体积素材数据无限制写入日志。

### 1.3 非目标

首期不实现以下能力：

- 不接入完整 APM 平台、Grafana、Tempo、Jaeger 或云厂商观测系统。
- 不实现 OpenTelemetry trace 全链路打点，只保留后续接入空间。
- 不把完整用户正文、完整 prompt 历史、图片二进制或外部 API 原始响应全量写入日志。
- 不做离线数仓或周期性统计报表，首期只做在线聚合和 Redis 缓存。
- 不把任务级日志查询缓存作为强依赖；任务级查询优先保证实时性和排障可用性。

## 2. 当前项目事实

### 2.1 已有创作主链路

当前主链路为：

```text
ArticleRunService
-> ArticleCreationRunner
-> title_agent
-> outline_agent
-> body_agent
-> asset_analysis_agent
-> VisualAssetOrchestrator / asset_generation_agent
-> ArticleComposer
-> ArticleVersion
```

5 个主智能体分别承担：

| 智能体 | 职责 | 当前主要输出 |
| --- | --- | --- |
| `title_agent` | 标题生成 | `TitleResult` |
| `outline_agent` | 大纲生成 | `OutlineResult` |
| `body_agent` | 正文创作 | `BodyResult` |
| `asset_analysis_agent` | 配图分析 | `VisualAssetPlan` |
| `asset_generation_agent` | 配图生成与素材编排 | 素材结果和正文插图位置 |

当前 `ArticleCreationRunner` 已发布 `agent.started` 与 `agent.completed` SSE 事件，并在 `run.state_json.agent_audit` 中记录 prompt 版本、prompt hash、schema、模型、provider、温度和 retry 配置。

### 2.2 已有日志表

当前后端已经有 `AgentExecutionLog` 模型和 `agent_execution_logs` 数据表，包含以下字段：

| 字段 | 当前用途 |
| --- | --- |
| `id` | 日志 ID。 |
| `run_id` | 关联创作任务。 |
| `user_id` | 关联用户。 |
| `agent_name` | 智能体名称。 |
| `node_name` | 节点名称。 |
| `status` | 当前记录状态。 |
| `input_summary` | 输入摘要。 |
| `output_summary` | 输出摘要。 |
| `model` | 使用模型。 |
| `prompt_tokens` | 输入 token。 |
| `completion_tokens` | 输出 token。 |
| `cost_usd` | 预估成本。 |
| `duration_ms` | 执行耗时。 |
| `error_code` | 错误代码。 |
| `error_message` | 错误信息。 |
| `created_at` / `updated_at` | 创建和更新时间。 |

### 2.3 当前问题

当前 runner 中 `_log_agent_start()` 和 `_log_agent_completed()` 分别新增一条日志记录：

```text
agent started -> insert status=running
agent completed -> insert status=completed
```

这会带来几个问题：

- 开始与完成不是同一条记录，不能直接得到单次执行的 `start_time`、`end_time` 和 `duration_ms`。
- 失败发生在智能体内部时，缺少针对失败智能体的统一 `FAILED` 收尾记录。
- 外层异常处理会先 `session.rollback()`，如果日志和主流程共用同一个事务，失败日志可能一起被回滚。
- 统计服务需要从多条记录中推断一次执行，查询复杂且容易误算。
- 当前字段只包含摘要，不满足需求中的 `prompt`、`inputData`、`outputData` 结构化查询和排障诉求。

## 3. 外部依据与设计原则

### 3.1 外部依据

本方案基于上一轮联网搜索和 Context7 查询结果：

- SQLAlchemy 2.0 支持使用 `select()`、`func.count()`、`func.avg()`、`group_by()` 构建聚合查询，适合智能体统计接口。
- SQLAlchemy async 文档强调 `AsyncSession` 是有状态对象，并发任务应使用独立 session；日志写入和主创作事务需要谨慎隔离。
- FastAPI 的 `yield` dependency 和上下文管理器可以在异常路径中执行清理逻辑，适合对请求或服务对象做统一收尾。
- Python `contextlib.asynccontextmanager` 支持用 `try / yield / finally` 封装异步上下文，适合实现智能体执行计时与异常捕获。
- Redis 官方 cache-aside 模式建议 `GET -> cache miss -> DB query -> SET EX TTL`，适合管理端统计数据缓存，并用 TTL 控制可接受的短期陈旧。

### 3.2 设计原则

- 日志完整性优先于统计便利性。失败路径必须能落库。
- 主流程性能优先。日志字段需要摘要、截断和脱敏，避免把大体积内容写入热表。
- 一次执行一条记录。避免从 `running` 和 `completed` 两条记录拼接执行过程。
- 查询接口按权限收敛。普通用户只能看自己的任务，管理员才能看全局统计。
- 统计允许短期陈旧。管理端聚合统计可接受 1 小时 Redis 缓存，任务级排障日志不依赖长缓存。
- 兼容现有模型。首期保留已有字段，通过增量迁移补齐字段，不重建整张表。

## 4. 数据模型设计

### 4.1 表名

继续使用现有表：

```text
agent_execution_logs
```

### 4.2 字段设计

建议在现有字段基础上增量补齐以下字段：

| 字段 | 类型建议 | 必填 | 索引 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | string(40) | 是 | PK | 日志 ID，沿用 `aglog_` 前缀。 |
| `run_id` | string(40) | 是 | 是 | 关联 `article_runs.id`。 |
| `user_id` | string(40) | 是 | 是 | 关联 `users.id`，用于权限过滤和后台统计。 |
| `agent_name` | string(80) | 是 | 是 | 智能体名称。 |
| `node_name` | string(120) | 是 | 否 | 节点名称，当前可与 `agent_name` 相同。 |
| `attempt` | int | 是 | 是 | 同一任务、同一智能体的第几次执行。默认 1。 |
| `status` | string(32) | 是 | 是 | `RUNNING`、`SUCCESS`、`FAILED`。 |
| `start_time` | datetime(tz) | 是 | 是 | 智能体开始时间。 |
| `end_time` | datetime(tz) | 否 | 否 | 智能体结束时间。 |
| `duration_ms` | int | 否 | 否 | 执行耗时，成功和失败都应写入。 |
| `model` | string(120) | 否 | 否 | 使用模型或内部 orchestrator 名称。 |
| `provider` | string(80) | 否 | 是 | 模型或素材 provider。 |
| `prompt_version` | string(120) | 否 | 否 | Prompt 版本。 |
| `prompt_hash` | string(128) | 否 | 否 | Prompt hash，用于追溯而非直接展示全文。 |
| `prompt` | text | 否 | 否 | 脱敏和截断后的 prompt。 |
| `input_summary` | text | 否 | 否 | 输入摘要，继续保留。 |
| `output_summary` | text | 否 | 否 | 输出摘要，继续保留。 |
| `input_data` | JSON | 否 | 否 | 脱敏和截断后的结构化输入。 |
| `output_data` | JSON | 否 | 否 | 脱敏和截断后的结构化输出。 |
| `prompt_tokens` | int | 否 | 否 | 输入 token。 |
| `completion_tokens` | int | 否 | 否 | 输出 token。 |
| `cost_usd` | numeric(10,6) | 否 | 否 | 预估成本。 |
| `error_code` | string(80) | 否 | 是 | 失败错误码。 |
| `error_message` | text | 否 | 否 | 脱敏和截断后的错误信息。 |
| `metadata_json` | JSON | 否 | 否 | schema、temperature、retry、style、asset provider 等扩展信息。 |
| `created_at` | datetime(tz) | 是 | 否 | 创建时间。 |
| `updated_at` | datetime(tz) | 是 | 否 | 更新时间。 |

### 4.3 状态枚举

首期统一使用大写状态：

| 状态 | 说明 |
| --- | --- |
| `RUNNING` | 智能体已开始执行，但尚未完成。 |
| `SUCCESS` | 智能体执行成功并完成输出。 |
| `FAILED` | 智能体执行失败，已记录错误信息。 |

历史数据兼容：

- 旧 `running` 可按查询层映射为 `RUNNING`。
- 旧 `completed` 可按查询层映射为 `SUCCESS`。
- 后续迁移可选择一次性更新历史状态，也可以只在新代码中写入新状态。

### 4.4 索引设计

建议新增或调整索引：

| 索引 | 字段 | 目的 |
| --- | --- | --- |
| `ix_agent_execution_logs_run_agent_attempt` | `run_id, agent_name, attempt` | 任务详情页按智能体和执行轮次查询。 |
| `ix_agent_execution_logs_run_status` | `run_id, status` | 任务级成功/失败汇总。 |
| `ix_agent_execution_logs_agent_status_start` | `agent_name, status, start_time` | 管理端按智能体、状态和时间窗口聚合。 |
| `ix_agent_execution_logs_user_start` | `user_id, start_time` | 用户维度排障和统计。 |
| `ix_agent_execution_logs_start_time` | `start_time` | 全局时间窗口查询。 |
| `ix_agent_execution_logs_error_code` | `error_code` | 错误分布统计。 |

### 4.5 JSON 字段兼容策略

项目当前支持 MySQL 生产环境和 SQLite 测试环境。建议：

- SQLAlchemy 模型使用 `JSON` 类型。
- MySQL 迁移中使用 `sa.JSON()`。
- SQLite 测试环境由 SQLAlchemy 方言处理为兼容类型。
- JSON 字段只保存脱敏后的轻量内容，不依赖 JSON path 作为首期核心查询条件。

## 5. 日志记录服务设计

### 5.1 服务职责

新增服务建议命名：

```text
backend/app/services/agent_execution_logs.py
```

核心类：

```text
AgentExecutionLogger
AgentLogPayloadSanitizer
AgentExecutionLogRepository
```

职责划分：

| 组件 | 职责 |
| --- | --- |
| `AgentExecutionLogger` | 提供 `observe_agent()` 异步上下文，负责状态流转、计时、异常捕获和事件发布。 |
| `AgentLogPayloadSanitizer` | 对 prompt、input、output、error 做脱敏、截断和摘要生成。 |
| `AgentExecutionLogRepository` | 封装插入、更新、查询和统计 SQL。 |

### 5.2 上下文管理器接口

建议调用方式：

```python
async with self.agent_logger.observe_agent(
    run=run,
    agent_name="title_agent",
    node_name="title_agent",
    model=model,
    provider="deepseek",
    prompt_version=prompt_version,
    prompt=prompt,
    input_data={
        "topic": run.input_json.get("topic"),
        "audience": run.input_json.get("audience"),
        "article_style": run.input_json.get("article_style"),
    },
    metadata={
        "schema_name": "TitleResult",
        "temperature": 0.4,
        "semantic_retries": self.settings.ai_semantic_max_retries,
    },
) as execution:
    result = await self._complete_schema_json(...)
    execution.set_output(
        output_summary=result.candidates[0].title,
        output_data=result.model_dump(),
    )
```

### 5.3 执行流程

```text
进入 observe_agent
-> 计算 attempt
-> 插入 RUNNING 日志，写 start_time
-> 发布 agent.started
-> 执行业务代码
   -> 成功：记录 output_summary/output_data
   -> 失败：捕获异常信息
-> 计算 end_time 和 duration_ms
-> 更新同一条日志为 SUCCESS 或 FAILED
-> 发布 agent.completed 或 agent.failed
-> 失败时重新抛出异常，让主流程继续进入 run.failed
```

### 5.4 事务边界

日志写入不应完全依赖创作主事务。建议采用以下策略：

1. `RUNNING` 插入使用独立短会话提交。
2. `SUCCESS` 或 `FAILED` 更新使用独立短会话提交。
3. 业务主流程继续使用原有 runner 的 `self.session`。
4. 日志上下文只保存 `run_id`、`user_id` 和必要快照，不持有跨事务 ORM 对象。

原因：

- 当前 runner 在异常时会执行 rollback，若日志与主流程共用同一事务，失败日志可能被回滚。
- 独立短会话可以保证“即使文章生成失败，也能看到哪个智能体失败”。
- SQLAlchemy async 文档强调 `AsyncSession` 是有状态事务对象，不适合跨并发任务共享；日志服务使用独立 sessionmaker 更符合边界。

### 5.5 与 SSE 事件关系

日志表和 SSE 事件职责不同：

| 能力 | 用途 | 生命周期 |
| --- | --- | --- |
| SSE 事件 | 前端实时展示进度和断线回放。 | 任务执行期和近期回放。 |
| `agent_execution_logs` | 排障、审计、统计、后台查询。 | 长期持久化。 |

上下文管理器应继续发布：

- `agent.started`
- `agent.completed`
- `agent.failed`

事件 payload 建议包含：

```json
{
  "agent_name": "title_agent",
  "agent_index": 1,
  "log_id": "aglog_xxx",
  "duration_ms": 1234,
  "status": "SUCCESS"
}
```

失败事件额外包含：

```json
{
  "error_code": "article_generation_failed",
  "error_message": "脱敏后的错误摘要"
}
```

## 6. Prompt、输入和输出记录策略

### 6.1 完整性与性能平衡

日志记录需要服务排障，但不能无节制写入：

- Prompt 可以帮助复现模型问题，但可能包含用户选题、风格和上下文。
- 输入输出可以帮助定位 schema、fallback、质量门问题，但正文和素材结果可能很大。
- 错误信息可能包含第三方 API 响应、URL、请求 ID 或敏感字段。

因此首期采用“摘要优先、结构化关键字段、有限全文”的策略。

### 6.2 字段大小限制

建议默认限制：

| 字段 | 限制 |
| --- | --- |
| `prompt` | 脱敏后最多 20KB。 |
| `input_data` | JSON 序列化后最多 64KB。 |
| `output_data` | JSON 序列化后最多 64KB。 |
| `error_message` | 脱敏后最多 8KB。 |
| `input_summary` | 最多 2KB。 |
| `output_summary` | 最多 2KB。 |

超过限制时：

- 保留前部关键内容。
- 增加 `metadata_json.truncated=true`。
- 增加 `metadata_json.original_size_bytes`。
- 对完整内容计算 hash，便于排障时关联应用日志。

### 6.3 脱敏规则

需要递归处理 dict/list/string，命中以下 key 或模式时替换为 `[REDACTED]`：

- `api_key`
- `token`
- `secret`
- `password`
- `authorization`
- `cookie`
- `csrf`
- `session`
- `stripe`
- `cos_secret`
- `access_key`
- `refresh_token`

错误信息中也需要清理：

- Bearer token。
- URL query 中的密钥参数。
- 对象存储签名 URL。
- 第三方 API 原始鉴权头。

### 6.4 各智能体建议记录内容

| 智能体 | `input_data` | `output_data` | `output_summary` |
| --- | --- | --- | --- |
| `title_agent` | topic、audience、tone、article_style、prompt_version | 标题候选、推荐 ID、质量评分摘要 | 推荐标题 |
| `outline_agent` | selected_title、topic、expected_length、style | 大纲章节标题、目标和字数 | 大纲 summary |
| `body_agent` | selected_title、大纲摘要、style | 章节数量、字数、正文 hash，不默认保存完整正文 | `N 个章节，M 字符` |
| `asset_analysis_agent` | 标题、大纲摘要、正文语义段落数量、provider 偏好 | 配图槽位、provider、caption、placement | `N 个配图槽` |
| `asset_generation_agent` | approved_asset_plan、provider 策略摘要 | 素材数量、provider、storage_url hash、失败 provider | `N 个素材` |

## 7. 查询接口设计

### 7.1 按任务查询智能体日志

接口：

```http
GET /api/articles/runs/{run_id}/agent-logs
```

权限：

- 普通用户：只能查询自己的 `ArticleRun`。
- 管理员：可以查询任意任务。
- 被软删除或不可见的任务沿用文章任务详情的权限规则。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_payload` | boolean | 否 | `false` | 是否返回 `prompt`、`input_data`、`output_data`。普通用户默认不返回 prompt。 |
| `status` | string | 否 | 无 | 按 `RUNNING`、`SUCCESS`、`FAILED` 过滤。 |
| `agent_name` | string | 否 | 无 | 按智能体过滤。 |

成功响应：

```json
{
  "run_id": "run_xxx",
  "summary": {
    "total_agents": 5,
    "running_count": 0,
    "success_count": 4,
    "failed_count": 1,
    "total_duration_ms": 128000,
    "slowest_agent": "body_agent",
    "first_started_at": "2026-05-22T10:00:00Z",
    "last_finished_at": "2026-05-22T10:02:08Z"
  },
  "items": [
    {
      "id": "aglog_xxx",
      "run_id": "run_xxx",
      "agent_name": "title_agent",
      "node_name": "title_agent",
      "attempt": 1,
      "status": "SUCCESS",
      "start_time": "2026-05-22T10:00:00Z",
      "end_time": "2026-05-22T10:00:03Z",
      "duration_ms": 3000,
      "model": "deepseek-chat",
      "provider": "deepseek",
      "prompt_version": "title_agent_v1",
      "prompt_hash": "sha256:...",
      "input_summary": "AI 如何改变个人知识管理",
      "output_summary": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
      "prompt_tokens": 1200,
      "completion_tokens": 400,
      "cost_usd": "0.000120",
      "error_code": null,
      "error_message": null,
      "created_at": "2026-05-22T10:00:00Z",
      "updated_at": "2026-05-22T10:00:03Z"
    }
  ]
}
```

错误响应：

| HTTP | `detail.code` | 说明 |
| --- | --- | --- |
| 401 | `not_authenticated` | 未登录。 |
| 403 | `permission_denied` | 非任务 owner 且非管理员。 |
| 404 | `run_not_found` | 任务不存在或不可见。 |
| 422 | FastAPI validation error | 查询参数非法。 |

前端 TypeScript 类型建议：

```ts
export type AgentExecutionStatus = 'RUNNING' | 'SUCCESS' | 'FAILED'

export interface AgentExecutionLogItem {
  id: string
  run_id: string
  agent_name: string
  node_name: string
  attempt: number
  status: AgentExecutionStatus
  start_time: string
  end_time: string | null
  duration_ms: number | null
  model: string | null
  provider: string | null
  prompt_version: string | null
  prompt_hash: string | null
  input_summary: string | null
  output_summary: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cost_usd: string | null
  error_code: string | null
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface AgentExecutionLogSummary {
  total_agents: number
  running_count: number
  success_count: number
  failed_count: number
  total_duration_ms: number
  slowest_agent: string | null
  first_started_at: string | null
  last_finished_at: string | null
}

export interface AgentExecutionLogResponse {
  run_id: string
  summary: AgentExecutionLogSummary
  items: AgentExecutionLogItem[]
}
```

### 7.2 管理端智能体统计接口

接口：

```http
GET /api/admin/agent-metrics
```

权限：

- 仅管理员可访问。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `from` | datetime | 否 | 最近 24 小时 | 统计开始时间。 |
| `to` | datetime | 否 | 当前时间 | 统计结束时间。 |
| `agent_name` | string | 否 | 无 | 只统计某个智能体。 |
| `status` | string | 否 | 无 | 按状态过滤。 |
| `granularity` | string | 否 | `none` | 可选 `none`、`hour`、`day`。 |
| `refresh` | boolean | 否 | `false` | 是否绕过 Redis 缓存强制刷新。 |

成功响应：

```json
{
  "window": {
    "from": "2026-05-21T10:00:00Z",
    "to": "2026-05-22T10:00:00Z",
    "cache_hit": true,
    "cache_ttl_seconds": 3500
  },
  "overall": {
    "execution_count": 500,
    "success_count": 470,
    "failed_count": 30,
    "success_rate": 0.94,
    "failure_rate": 0.06,
    "avg_duration_ms": 9600,
    "max_duration_ms": 120000,
    "total_duration_ms": 4800000,
    "prompt_tokens": 1000000,
    "completion_tokens": 400000,
    "cost_usd": "3.520000"
  },
  "by_agent": [
    {
      "agent_name": "body_agent",
      "execution_count": 100,
      "success_count": 93,
      "failed_count": 7,
      "success_rate": 0.93,
      "avg_duration_ms": 42000,
      "max_duration_ms": 120000,
      "cost_usd": "1.950000"
    }
  ],
  "errors": [
    {
      "agent_name": "asset_generation_agent",
      "error_code": "asset_provider_timeout",
      "count": 12
    }
  ]
}
```

错误响应：

| HTTP | `detail.code` | 说明 |
| --- | --- | --- |
| 401 | `not_authenticated` | 未登录。 |
| 403 | `admin_required` | 非管理员。 |
| 422 | FastAPI validation error | 时间范围、状态或粒度参数非法。 |

## 8. 统计服务与 Redis 缓存设计

### 8.1 统计服务

新增服务建议命名：

```text
AgentMetricsService
```

核心方法：

```python
async def get_agent_metrics(
    *,
    from_time: datetime,
    to_time: datetime,
    agent_name: str | None,
    status: str | None,
    granularity: str,
    refresh: bool,
) -> AgentMetricsResponse:
    ...
```

服务流程：

```text
构造 cache key
-> refresh=false 时读取 Redis
   -> 命中：返回缓存结果
   -> 未命中：查询数据库
-> 聚合 agent_execution_logs
-> 序列化响应
-> 写入 Redis，EX=3600
-> 返回响应
```

### 8.2 Redis key 设计

建议 key：

```text
agent_metrics:v1:{from_ts}:{to_ts}:{granularity}:{agent_name}:{status}
```

示例：

```text
agent_metrics:v1:1716285600:1716372000:none:all:all
```

TTL：

```text
3600 seconds
```

### 8.3 缓存命中策略

- `refresh=false`：先读 Redis。
- `refresh=true`：跳过 Redis 读取，重新查 DB 并覆盖缓存。
- 时间窗口包含当前时刻时，允许最多 1 小时短期陈旧。
- 时间窗口完全早于当前小时，可以使用更长 TTL，但首期统一 1 小时，减少复杂度。

### 8.4 Redis 不可用策略

Redis 不可用时：

- 统计接口降级为直接查数据库。
- 响应中 `cache_hit=false`，`cache_unavailable=true`。
- 不应因为 Redis 失败导致管理员完全无法查看统计。
- 应记录应用日志，便于运维发现缓存异常。

## 9. 数据库聚合设计

### 9.1 总体统计

统计条件：

```text
start_time >= from_time
start_time < to_time
status in RUNNING/SUCCESS/FAILED
```

首期核心聚合：

- `execution_count`: `count(id)`
- `success_count`: `count(id) where status = SUCCESS`
- `failed_count`: `count(id) where status = FAILED`
- `avg_duration_ms`: `avg(duration_ms)`
- `max_duration_ms`: `max(duration_ms)`
- `total_duration_ms`: `sum(duration_ms)`
- `prompt_tokens`: `sum(prompt_tokens)`
- `completion_tokens`: `sum(completion_tokens)`
- `cost_usd`: `sum(cost_usd)`

### 9.2 按智能体统计

按 `agent_name` 分组：

```text
group by agent_name
```

用于定位：

- 哪个 Agent 最慢。
- 哪个 Agent 失败率最高。
- 哪个 Agent 成本最高。

### 9.3 错误分布

按 `agent_name` 和 `error_code` 分组：

```text
where status = FAILED
group by agent_name, error_code
order by count desc
```

`error_message` 不参与 group by，避免高基数字段拖慢查询。

### 9.4 P95/P99 策略

首期不强制实现 P95/P99。

后续可选方案：

- MySQL 8 使用窗口函数近似计算。
- 限定时间窗口后在 Python 侧计算。
- 增加离线聚合表或定时任务预计算。

## 10. 权限、安全与隐私

### 10.1 权限边界

| 接口 | 普通用户 | 管理员 |
| --- | --- | --- |
| `GET /api/articles/runs/{run_id}/agent-logs` | 只能看自己的任务。默认不返回 prompt。 | 可看所有任务，可按需返回 prompt 和结构化 payload。 |
| `GET /api/admin/agent-metrics` | 禁止访问。 | 可访问全局统计。 |

### 10.2 Prompt 可见性

普通用户默认不返回 `prompt`，原因：

- Prompt 是平台内部提示词资产。
- Prompt 可能包含系统策略、质量门规则或 provider fallback 细节。
- Prompt 里可能拼接了用户输入，需要先完成脱敏。

如果未来产品希望用户查看“模型使用说明”，应设计独立的安全摘要字段，而不是直接暴露内部 prompt。

### 10.3 输入输出可见性

普通用户查询任务日志时：

- 可看到 `input_summary`、`output_summary`、耗时、状态、模型和错误摘要。
- 默认不返回 `input_data`、`output_data`。

管理员查询任务日志时：

- 可以通过 `include_payload=true` 查看脱敏后的结构化输入输出。
- 不应展示完整正文、完整素材 URL 签名或第三方原始响应。

### 10.4 敏感日志防护

必须补测试覆盖：

- token、secret、password 字段递归脱敏。
- Authorization header 脱敏。
- Stripe、COS、OpenAI、DeepSeek、Gemini 等关键字脱敏。
- 超长 prompt 和 JSON payload 被截断。
- 错误信息中的签名 URL 被清理。

## 11. 后端实现方案

### 11.1 新增或调整文件

建议涉及文件：

```text
backend/app/models/observability.py
backend/migrations/versions/<timestamp>_agent_execution_log_metrics.py
backend/app/services/agent_execution_logs.py
backend/app/schemas/agent_execution_logs.py
backend/app/api/routes/article_runs.py
backend/app/api/routes/admin.py
backend/app/workflows/article_creation/runner.py
backend/tests/test_agent_execution_logs.py
backend/tests/test_admin_agent_metrics.py
```

### 11.2 模型调整

`AgentExecutionLog` 需要补齐字段：

```python
attempt: Mapped[int]
start_time: Mapped[datetime]
end_time: Mapped[datetime | None]
provider: Mapped[str | None]
prompt_version: Mapped[str | None]
prompt_hash: Mapped[str | None]
prompt: Mapped[str | None]
input_data: Mapped[dict | None]
output_data: Mapped[dict | None]
metadata_json: Mapped[dict | None]
```

### 11.3 Runner 改造

将当前：

```python
await self._log_agent_start(...)
result = await ...
await self._log_agent_completed(...)
```

改为：

```python
async with self.agent_logger.observe_agent(...) as execution:
    result = await ...
    execution.set_output(...)
```

需要覆盖的节点：

- `_generate_title()`
- `_generate_outline()`
- `_generate_body()`
- `_plan_assets()`
- `_generate_assets()`

### 11.4 失败处理

如果智能体内部抛出异常：

1. `observe_agent()` 更新当前日志为 `FAILED`。
2. 记录 `error_code` 和 `error_message`。
3. 发布 `agent.failed`。
4. 重新抛出异常。
5. 外层 `run()` 继续 `_mark_failed()`，写入 `run.failed`。

这样可以同时回答：

- 哪个智能体失败了。
- 整个任务为什么失败。

### 11.5 兼容 HITL resume

HITL 模式下任务可能分阶段执行：

```text
title_agent -> waiting_title
resume-title -> outline_agent
...
```

日志设计不依赖一次 worker 完成所有智能体。每次进入具体智能体时独立记录即可。

`attempt` 计算建议：

```text
select max(attempt)
where run_id = ?
and agent_name = ?
```

新执行：

- 如果没有历史记录，`attempt=1`。
- 如果上一次同智能体已 `FAILED` 后重试，`attempt=max+1`。
- 如果同一个智能体不应重复执行但被重复调用，保留日志并由业务状态机决定是否阻断。

## 12. 前端与管理后台设计

### 12.1 工作台任务详情

工作台可在现有 Agent timeline 基础上补充：

- 单个 Agent 耗时。
- 失败 Agent 的错误摘要。
- 任务总耗时。
- 最慢 Agent 标识。

普通用户界面建议只展示：

- 智能体名称。
- 状态。
- 耗时。
- 简短输出摘要。
- 失败摘要。

不展示 prompt、内部 retry 配置和完整 payload。

### 12.2 管理后台统计

管理后台可新增智能体指标面板：

- 时间范围选择。
- 总执行次数、成功率、失败率。
- 平均耗时和最大耗时。
- 各 Agent 耗时排行。
- 各 Agent 失败率排行。
- 错误码分布。
- token 与成本汇总。

首期前端可以先只接 API，不强制完成复杂图表。后续再根据运营需要增加趋势图。

## 13. 迁移与兼容

### 13.1 Alembic 迁移

迁移内容：

- 添加新列。
- 添加索引。
- 为新列设置合理 nullable 策略。

兼容历史数据：

- `start_time` 对历史数据可回填为 `created_at`。
- `end_time` 可暂为空。
- `attempt` 回填为 1。
- `status` 可暂保留旧值，由查询层兼容；或一次性转换为新枚举。

建议首期迁移策略：

1. 添加新字段，允许部分 nullable。
2. 新代码只写新状态。
3. 查询层兼容旧状态。
4. 后续如需要再做历史状态清洗迁移。

### 13.2 回滚策略

如果上线后发现日志写入影响主链路：

- 可以通过配置关闭结构化 payload 写入，仅保留摘要和耗时。
- 可以保留上下文管理器，但跳过 prompt、input_data、output_data。
- 不建议完全关闭 `RUNNING/SUCCESS/FAILED` 状态记录，否则会失去排障能力。

建议新增配置：

```text
AGENT_EXECUTION_LOG_ENABLED=true
AGENT_EXECUTION_LOG_PAYLOAD_ENABLED=true
AGENT_EXECUTION_LOG_PROMPT_ENABLED=false
AGENT_EXECUTION_LOG_MAX_PROMPT_BYTES=20480
AGENT_EXECUTION_LOG_MAX_JSON_BYTES=65536
AGENT_METRICS_CACHE_TTL_SECONDS=3600
```

## 14. 测试方案

### 14.1 单元测试

覆盖：

- `AgentLogPayloadSanitizer` 递归脱敏。
- prompt 截断。
- JSON payload 截断。
- `duration_ms` 计算。
- `RUNNING -> SUCCESS` 状态更新。
- `RUNNING -> FAILED` 状态更新。
- 失败后异常重新抛出。

### 14.2 集成测试

覆盖：

- 创建任务并执行成功后，5 个智能体各有一条 `SUCCESS` 日志。
- 每条日志都有 `start_time`、`end_time`、`duration_ms`。
- 模拟某个智能体失败后，对应日志为 `FAILED`，任务为 `failed`。
- HITL 模式分段执行时，日志按实际执行阶段生成。
- 任务级日志接口只允许 owner 或 admin 访问。
- 普通用户不能查询他人任务日志。

### 14.3 统计接口测试

覆盖：

- `GET /api/admin/agent-metrics` 只允许管理员访问。
- 按时间窗口统计执行次数、成功数、失败数、平均耗时。
- 按 `agent_name` 分组正确。
- 错误码分布正确。
- Redis 命中时不重复查数据库。
- `refresh=true` 时绕过缓存。
- Redis 不可用时降级查数据库。

### 14.4 回归验证命令

实现完成后建议执行：

```bash
backend/.venv/bin/python -m pytest \
  backend/tests/test_agent_execution_logs.py \
  backend/tests/test_admin_agent_metrics.py \
  backend/tests/test_article_generation_workflow.py \
  backend/tests/test_article_runs.py
```

如涉及前端展示，再执行：

```bash
npm run test:unit
npm run build
```

如涉及真实工作台展示，再补真实浏览器验证。

## 15. 分阶段实施计划

### 阶段一：数据模型与服务层

- Alembic 增量迁移。
- SQLAlchemy 模型补字段。
- 新增日志服务、repository 和 sanitizer。
- 新增上下文管理器。
- 单元测试覆盖成功、失败、脱敏和截断。

### 阶段二：Runner 接入

- 替换 5 个智能体的 `_log_agent_start()` 和 `_log_agent_completed()`。
- 保留或删除旧 helper，避免重复写日志。
- 确认 SSE `agent.started`、`agent.completed`、`agent.failed` 语义不破坏前端现有 timeline。
- 集成测试覆盖 5 个智能体日志。

### 阶段三：任务级查询接口

- 新增 `GET /api/articles/runs/{run_id}/agent-logs`。
- 补 Pydantic schema。
- 补权限测试和响应结构测试。
- 同步更新 `docs/api/ai-core-creation-api.md`。

### 阶段四：管理端统计接口与 Redis 缓存

- 新增或完善 `GET /api/admin/agent-metrics`。
- 实现聚合查询。
- 接入 Redis cache-aside。
- 补缓存命中、刷新和 Redis 不可用测试。
- 同步更新 API 文档和状态文档。

### 阶段五：前端展示增强

- 工作台 Agent timeline 展示耗时。
- 管理后台展示智能体统计卡片和列表。
- 补前端单元测试。
- 根据风险补浏览器联调。

## 16. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 日志写入拖慢主流程 | 用户等待时间增加 | 日志使用短事务；payload 可配置关闭；限制字段大小。 |
| 失败日志被 rollback | 无法定位失败智能体 | 日志写入使用独立短会话。 |
| prompt 或输入输出泄露敏感信息 | 安全与合规风险 | 默认脱敏、截断；普通用户不返回 prompt；管理员也只看脱敏内容。 |
| JSON payload 过大 | 数据库膨胀、查询变慢 | 限制 64KB；正文只存 hash、字数和摘要。 |
| Redis 缓存陈旧 | 管理端看到非实时统计 | 响应返回 cache 信息；支持 `refresh=true`；TTL 1 小时。 |
| 历史状态不兼容 | 统计结果误差 | 查询层兼容旧 `running/completed`；新代码统一写大写状态。 |
| 多 worker 并发下 attempt 竞争 | 重试轮次重复 | 首期低概率接受；后续可加唯一索引或数据库锁。 |

## 17. 验收标准

本功能进入 `Ready for Human QA` 前应满足：

- `agent_execution_logs` 每次智能体执行只生成一条主记录。
- 成功日志包含 `start_time`、`end_time`、`duration_ms`、`SUCCESS` 状态。
- 失败日志包含 `FAILED`、`error_code`、`error_message` 和耗时，并且不被任务 rollback 清除。
- 任务级查询接口可以返回 5 个智能体日志和任务汇总。
- 普通用户无法查询他人任务日志。
- 管理员统计接口可以返回全局成功率、失败率、平均耗时和按智能体分组统计。
- Redis 缓存命中、未命中、刷新和不可用降级均有测试覆盖。
- Prompt、input、output 和 error 均经过脱敏与截断。
- 后端接口文档已同步更新到 `docs/api/`。
- 当前实现状态已同步更新到 `docs/status/`。
- 与风险匹配的自动化测试和必要浏览器验证已执行并记录。

## 18. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-22 | v0.1 | 创建正式设计文档，状态为 Review，等待确认是否进入实现。 |
| 2026-05-22 | v0.2 | 用户确认进入完整开发实现，方案状态更新为 Approved。 |

## 19. 参考资料

- FastAPI Dependencies with yield: https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/
- Python contextlib asynccontextmanager: https://docs.python.org/3/library/contextlib.html
- SQLAlchemy 2.0 asyncio: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- SQLAlchemy 2.0 SELECT and group_by: https://docs.sqlalchemy.org/en/20/tutorial/data_select.html
- Redis cache-aside: https://redis.io/docs/latest/develop/use-cases/cache-aside/
