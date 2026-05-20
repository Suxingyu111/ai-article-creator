# AI 核心创作流程接口文档

更新时间：2026-05-20

本文档记录 AI 核心创作流程本批次新增和变更的接口行为，覆盖创作任务异步执行、默认自动创作闭环、可选 Human-in-the-loop 标题/大纲确认、SSE 实时事件、文章管理、文章版本读取和素材读取。用户认证、CSRF、会员权益和基础错误结构沿用 `docs/api/user-module-api.md` 与 `docs/api/backend-initial-api.md`。

## 通用权限规则

- 除健康检查外，本文档所有接口都要求登录态。
- 所有文章、创作任务、素材和版本查询都按当前登录用户 `user_id` 隔离。
- 写接口必须携带 `X-CSRF-Token`。
- 普通用户不能访问其他用户的 `article_id`、`run_id` 或 `asset_id`。

## 创作任务创建行为变更

### `POST /api/articles/runs`

权限要求：需要登录，且需要 `X-CSRF-Token`。

本接口在原有创建 `articles`、`article_runs`、扣减 `article_generation` 配额、写入 `run.created` 的基础上，新增异步生成任务派发能力。请求体新增 `hitl_mode`，默认值为 `auto`：

- `auto`：标题和大纲由系统自动选择/确认，worker 会串行执行标题、大纲、正文、配图分析、配图生成和文章版本落库。
- `required`：标题和大纲都需要用户确认，worker 会分别停在 `waiting_title` 与 `waiting_outline`。

当 `ARTICLE_GENERATION_DISPATCH_MODE=local` 时：

- 创建任务或用户确认后会写入 `run.queued` 事件。
- FastAPI 在响应返回后用后台任务继续执行 `generate_article_run`。
- 本地开发不需要单独启动 arq worker，也能完成默认自动闭环和 `required` 模式下的确认后续执行。
- 后台任务仍会使用新的数据库 session，不占用原请求事务。

当 `ARTICLE_GENERATION_DISPATCH_MODE=arq` 时：

- 创建任务成功后会向 Redis/arq 入队 `generate_article_run`。
- arq job id 为 `article-run:{run_id}:{status}:{random}`；每个 HITL 阶段都会使用新的 job id，避免 arq 将确认后的后续阶段误判为重复任务。
- 系统写入 `run.queued` 事件。
- 接口仍快速返回，不等待 AI 生成完成。
- `hitl_mode=auto` 时 worker 默认一口气完成 5 个智能体流程；`hitl_mode=required` 时 worker 首次只执行标题生成 Agent，并在生成 `title.candidates.created` 后把任务状态置为 `waiting_title`。

当 `ARTICLE_GENERATION_DISPATCH_MODE=disabled` 时：

- 仅创建任务和初始事件。
- 不自动派发 worker，适用于测试、调试或手动执行 runner。

成功响应仍保持：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "created",
  "events_url": "/api/articles/runs/run_123/events"
}
```

TypeScript 类型建议：

```ts
type HitlMode = "auto" | "required";

interface ArticleRunCreateRequest {
  topic: string;
  audience?: string | null;
  tone?: string | null;
  target_platform?: string;
  expected_length?: number;
  visual_preference?: Array<"pexels" | "mermaid" | "iconify" | "giphy" | "svg" | "nano_banana">;
  hitl_mode?: HitlMode;
}
```

## Human-in-the-loop 确认接口

以下两个接口只在创建任务时传入 `hitl_mode=required`，并且任务已经进入对应等待状态时使用。默认 `hitl_mode=auto` 的任务会自动确认标题和大纲，不需要前端调用确认接口。

### `POST /api/articles/runs/{run_id}/resume-title`

权限要求：需要登录、只能操作自己的任务，且需要 `X-CSRF-Token`。

状态要求：任务必须处于 `waiting_title`。如果当前状态不是 `waiting_title`，返回 `409 invalid_run_state`。

请求体：

```json
{
  "selected_title": "AI 如何重塑个人知识管理",
  "source_candidate_id": "title_1",
  "user_edited": false,
  "feedback": "大纲里强调行动步骤"
}
```

行为：

- 保存用户确认后的标题到 `ArticleRun.selected_title` 和 `Article.title`。
- 写入 `run.status.changed` 与 `hitl.resumed` 事件。
- 将任务重新入队，worker 继续执行大纲生成 Agent。
- worker 生成 `outline.created` 后会把任务状态置为 `waiting_outline`，等待用户确认大纲。

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "running"
}
```

常见错误：

- `401 unauthenticated`：未登录或 session 无效。
- `403 csrf_invalid`：缺少或错误的 CSRF token。
- `404 run_not_found`：任务不存在或无权访问。
- `409 invalid_run_state`：任务还没有进入标题确认阶段，或已经进入后续阶段。

### `POST /api/articles/runs/{run_id}/resume-outline`

权限要求：需要登录、只能操作自己的任务，且需要 `X-CSRF-Token`。

状态要求：任务必须处于 `waiting_outline`。如果当前状态不是 `waiting_outline`，返回 `409 invalid_run_state`。

请求体：

```json
{
  "outline": [
    {
      "id": "section_1",
      "title": "为什么传统知识管理正在失效",
      "goal": "引出痛点",
      "key_points": ["收藏越来越多", "行动越来越少"],
      "expected_words": 600,
      "visual_hint": "痛点对比图"
    }
  ],
  "feedback": "正文需要更具体"
}
```

行为：

- 保存用户确认后的大纲到 `ArticleRun.approved_outline_json`。
- 写入 `run.status.changed` 与 `hitl.resumed` 事件。
- 将任务重新入队，worker 从正文创作 Agent 开始执行。
- 正文阶段通过 `body.delta` 流式推送 Markdown 片段。
- 正文完成后继续执行配图分析、配图生成、文章版本落库，并最终写入 `run.completed`。

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "generating_body"
}
```

TypeScript 类型建议：

```ts
interface ResumeTitleRequest {
  selected_title: string;
  source_candidate_id?: string | null;
  user_edited?: boolean;
  feedback?: string | null;
}

interface OutlineItem {
  id?: string;
  title: string;
  goal?: string | null;
  key_points?: string[];
  expected_words?: number | null;
  visual_hint?: string | null;
}

interface ResumeOutlineRequest {
  outline: OutlineItem[];
  feedback?: string | null;
}
```

## 创作任务事件流

### `GET /api/articles/runs/{run_id}/events`

权限要求：需要登录且只能订阅自己的任务。

查询参数：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `follow` | boolean | 否 | `false` | 为 `false` 时只回放历史事件并关闭连接；为 `true` 时持续轮询新事件，直到任务进入终态。 |

请求头：

| Header | 说明 |
| --- | --- |
| `Last-Event-ID` | 可传上次收到的 SSE id；当前实现使用事件 `sequence` 作为 SSE id。 |

响应类型：`text/event-stream`

事件帧示例：

```text
id: 4
event: body.delta
data: {"id":"evt_123","run_id":"run_123","event":"body.delta","sequence":4,"created_at":"2026-05-19T10:00:00Z","data":{"section_id":"section_1","delta":"正文片段"}}
```

前端推荐使用：

```ts
const source = new EventSource(`/api/articles/runs/${runId}/events?follow=true`, {
  withCredentials: true,
});
```

前端收到 `run.completed`、`run.failed` 或 `run.cancelled` 后应主动调用 `source.close()`。服务端会在终态事件后关闭连接，如果前端不关闭 `EventSource`，浏览器会按 SSE 标准自动重连，导致已结束任务重复回放。

客户端刷新页面、切换路由或主动关闭 `EventSource` 时，服务端会把这类 SSE 连接断开视为正常行为。SSE 接口不再使用请求级数据库 session 作为长连接依赖；登录态校验、历史事件回放和 `follow=true` 增量轮询都使用短数据库会话读取，避免长连接被取消时触发 asyncmy 连接终止异常或影响后续任务执行。

### 事件类型

| 事件名 | 说明 |
| --- | --- |
| `run.created` | 创作任务已创建。 |
| `run.queued` | 任务已派发到 arq 队列。 |
| `run.started` | worker 已开始执行。 |
| `run.status.changed` | 任务状态发生变化。 |
| `hitl.required` | 任务进入用户确认等待阶段，`data.hitl_type` 为 `title` 或 `outline`。 |
| `hitl.waiting` | 兼容旧前端的确认等待事件，字段与 `hitl.required` 一致。 |
| `hitl.resumed` | 用户确认标题/大纲，或 `auto` 模式下系统自动确认后，任务继续执行。 |
| `agent.started` | 某个智能体开始执行，包含 `agent_name` 和 `agent_index`。 |
| `agent.completed` | 某个智能体执行完成，包含 `agent_name` 和 `agent_index`。 |
| `title.candidates.created` | 标题候选已生成。 |
| `outline.created` | 大纲已生成。 |
| `body.section.started` | 正文章节开始生成。 |
| `body.delta` | 正文流式片段。 |
| `body.section.completed` | 正文章节生成完成。 |
| `body.completed` | 正文全部生成完成。 |
| `asset.semantic_blocks.created` | 正文语义段落锚点已解析完成，包含 `block_count` 和 `section_count`。 |
| `asset.plan.created` | 配图计划已生成。 |
| `asset.slot.started` | 某个配图槽开始处理，包含 `slot_id`、`section_id`、`target_block_id` 和 `provider`。 |
| `asset.candidates.created` | 某个配图槽候选素材已生成，包含 `provider`、`requested_provider` 和 `count`。 |
| `asset.candidates.scored` | 某个配图槽候选素材已完成匹配评分，包含 `best_score`、`passed` 和 `candidate_id`。 |
| `asset.slot.skipped` | 某个配图槽因低匹配、无候选或 provider 失败被跳过。 |
| `asset.persistence.retried` | 真实图库候选下载失败后，系统已按评分顺序尝试下一个候选，包含 `slot_id`、最终 `selected_candidate_id` 和 `error_count`。 |
| `asset.completed` | 某个素材已生成或持久化，包含 `provider`、`asset_type`、`storage_url`、`alt_text`、`caption`、`target_block_id` 和 `match_score`。 |
| `asset.placement.completed` | 某个素材已根据正文锚点插入目标段落之后。 |
| `asset.all_completed` | 所有素材处理完成，包含 `asset_count` 和 `skipped_count`。 |
| `article.version.created` | 文章版本已创建。 |
| `run.completed` | 创作任务完成。 |
| `run.failed` | 创作任务失败。 |
| `run.cancelled` | 创作任务取消。 |

## 文章管理接口

### `GET /api/articles`

权限要求：需要登录，只返回当前用户的文章。

查询参数：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `status` | string/null | 否 | `null` | 可选：`draft`、`generating`、`completed`、`archived`。 |
| `keyword` | string/null | 否 | `null` | 搜索标题或选题，最长 100。 |
| `page` | number | 否 | `1` | 页码，从 1 开始。 |
| `page_size` | number | 否 | `20` | 每页数量，范围 1 到 100。 |

成功响应：

```json
{
  "items": [
    {
      "id": "article_123",
      "title": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
      "topic": "AI 如何改变个人知识管理",
      "status": "completed",
      "current_version_id": "version_123",
      "latest_run_id": "run_123",
      "asset_count": 1,
      "updated_at": "2026-05-19T10:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

TypeScript 类型建议：

```ts
type ArticleStatus = "draft" | "generating" | "completed" | "archived";

interface ArticleListItem {
  id: string;
  title: string | null;
  topic: string;
  status: ArticleStatus;
  current_version_id: string | null;
  latest_run_id: string | null;
  asset_count: number;
  updated_at: string;
}
```

错误响应：

- `401 unauthenticated`：未登录或 session 无效。

### `GET /api/articles/{article_id}`

权限要求：需要登录，只能访问自己的文章。

成功响应：

```json
{
  "id": "article_123",
  "title": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
  "topic": "AI 如何改变个人知识管理",
  "status": "completed",
  "current_version_id": "version_123",
  "current_version": {
    "id": "version_123",
    "article_id": "article_123",
    "version_no": 1,
    "title": "AI 如何重塑个人知识管理：从信息收藏到智能行动",
    "outline": [],
    "content_json": {
      "type": "markdown"
    },
    "content_markdown": "# AI 如何重塑个人知识管理",
    "status": "completed",
    "created_by": "system",
    "created_at": "2026-05-19T10:00:00Z"
  },
  "latest_run_id": "run_123",
  "asset_count": 1,
  "created_at": "2026-05-19T10:00:00Z",
  "updated_at": "2026-05-19T10:00:00Z"
}
```

错误响应：

- `404 article_not_found`：文章不存在或当前用户无权访问。

### `GET /api/articles/{article_id}/versions`

权限要求：需要登录，只能访问自己的文章。

返回文章版本列表，按 `version_no` 降序排列。

### `GET /api/articles/{article_id}/assets`

权限要求：需要登录，只能访问自己的文章素材。

返回文章关联素材列表，按创建时间倒序排列。素材查询必须同时校验 `article_id` 归属和素材 `user_id`，不能通过素材记录访问其他用户资源。

素材响应现在会返回正文内联位置信息。前端应优先使用 `section_id`、`target_block_id`、`paragraph_index`、`match_score` 和 `selected_reason` 展示图片所属段落和匹配证据；完整调试信息仍保存在 `metadata` 中。

`storage_url` 当前有两种来源：

- 配置 `PEXELS_API_KEY` 且配图槽选择 `pexels` 时，后端会调用 Pexels Search API，下载选中的图片到 `GENERATED_ASSETS_DIR`，并返回 `/generated-assets/{run_id}/{slot_id}.jpg` 这类本地静态 URL。
- 未配置 Pexels、Pexels 无结果或候选语义评分低于槽位阈值时，后端会生成安全 SVG 概念图文件，并返回 `/generated-assets/{run_id}/{slot_id}.svg`。即使模型只返回 `pexels`，工作流也会自动追加 `svg` 作为系统级兜底，避免文章无图。
- 如果某个 Pexels 候选图片下载失败，后端不会立即退回 SVG，而是按 `AssetSelector` 的评分顺序尝试下一个真实图片候选；只有全部真实候选持久化失败时，才使用 SVG 兜底。发生候选下载重试时会写入 `asset.persistence.retried` 事件，素材 `metadata.persistence_fallback_errors` 会保留失败候选和错误类型。

前端本地开发需要代理 `/generated-assets` 到后端；生产环境需要保证该路径由 API 服务或同域静态服务托管。

成功响应：

```json
[
  {
    "id": "asset_123",
    "article_id": "article_123",
    "run_id": "run_123",
    "provider": "pexels",
    "asset_type": "image",
    "title": "知识管理行动闭环",
    "prompt": "knowledge management loop",
    "source_url": "https://www.pexels.com/photo/example-42/",
    "storage_url": "/generated-assets/run_123/asset_slot_1.jpg",
    "section_id": "section_1",
    "target_block_id": "section_1_p1",
    "paragraph_index": 1,
    "placement_kind": "inline",
    "match_score": 86,
    "selected_reason": "候选素材与段落意图匹配，综合评分 86。",
    "metadata": {
      "slot_id": "asset_slot_1",
      "section_id": "section_1",
      "target_block_id": "section_1_p1",
      "paragraph_index": 1,
      "anchor_hash": "a8f2c91e",
      "visual_intent": "围绕段落内容配图",
      "search_queries": ["AI knowledge management workspace notes laptop"],
      "alt_text": "AI 帮助知识管理形成行动闭环",
      "caption": "AI 让知识管理从信息堆积转向行动闭环。",
      "match_score": 86,
      "selected_reason": "候选素材与段落意图匹配，综合评分 86。",
      "persistence_status": "local_downloaded",
      "photographer": "Pexels Photographer",
      "photographer_url": "https://www.pexels.com/@photographer"
    },
    "created_at": "2026-05-19T10:00:00Z"
  }
]
```

TypeScript 类型建议：

```ts
interface ArticleAsset {
  id: string;
  article_id: string | null;
  run_id: string | null;
  provider: string;
  asset_type: string;
  title: string | null;
  prompt: string | null;
  source_url: string | null;
  storage_url: string | null;
  section_id?: string | null;
  target_block_id?: string | null;
  paragraph_index?: number | null;
  placement_kind?: string | null;
  match_score?: number | null;
  selected_reason?: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}
```

### `PATCH /api/articles/{article_id}`

权限要求：需要登录，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "title": "新的文章标题"
}
```

字段规则：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `title` | string/null | 否 | 文章标题，长度 1 到 255。 |

### `POST /api/articles/{article_id}/archive`

权限要求：需要登录，且需要 `X-CSRF-Token`。

行为说明：

- 将文章状态设置为 `archived`。
- 不删除文章版本、素材和创作任务事件。

成功响应：

```json
{
  "id": "article_123",
  "status": "archived"
}
```

## AI 与素材配置

新增环境变量：

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | `null` | DeepSeek API key。未配置时使用本地确定性生成器，便于开发验证。 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容 base URL。 |
| `DEEPSEEK_MODEL_FAST` | `deepseek-v4-flash` | 标题、大纲和配图分析默认模型。 |
| `DEEPSEEK_MODEL_PRO` | `deepseek-v4-pro` | 正文生成默认模型。 |
| `AI_REQUEST_TIMEOUT_SECONDS` | `120` | 非流式请求超时。 |
| `AI_STREAM_READ_TIMEOUT_SECONDS` | `300` | 流式读取超时预留。 |
| `AI_TRANSPORT_MAX_RETRIES` | `1` | SDK 传输层重试次数。 |
| `AI_SEMANTIC_MAX_RETRIES` | `2` | 结构化语义重试次数预留。 |
| `ARTICLE_GENERATION_DISPATCH_MODE` | `disabled` | `local` 时由 API 进程后台执行；`arq` 时派发独立 worker。 |
| `PEXELS_API_KEY` | `null` | Pexels API key。配置后 `pexels` 配图槽会搜索真实图库图片。 |
| `PEXELS_API_BASE_URL` | `https://api.pexels.com` | Pexels API base URL，测试环境可替换为 mock 服务。 |
| `GENERATED_ASSETS_DIR` | `generated-assets` | 后端保存下载图片和生成 SVG 的本地目录。相对路径按 API 进程工作目录解析。 |
| `GENERATED_ASSETS_URL_PATH` | `/generated-assets` | 生成素材的公开访问路径，FastAPI 会挂载为静态文件服务。 |
| `ASSET_DOWNLOAD_TIMEOUT_SECONDS` | `30` | Pexels 搜索和图片下载超时时间。 |
