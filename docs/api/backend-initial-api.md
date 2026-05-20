# 后端初始化接口文档

本文档记录后端初始化阶段已落地的创作任务接口。用户模块已接入真实 session 登录态，认证、当前用户、管理员和 CSRF 规则详见 `docs/api/user-module-api.md`。

## 通用错误结构

业务错误统一返回：

```json
{
  "code": "invalid_run_state",
  "detail": "当前任务状态为 created，需要 waiting_title 后才能继续。",
  "current_status": "created",
  "expected_status": "waiting_title"
}
```

常见业务错误：

- `unauthenticated`：未登录或 session 无效。
- `csrf_failed`：写请求未通过 CSRF 校验。
- `quota_insufficient`：当前会员额度不足。
- `feature_forbidden`：当前会员权益不支持请求的能力。
- `run_not_found`：创作任务不存在或当前用户无权访问。
- `invalid_run_state`：任务当前状态不允许执行该操作。
- `article_missing`：任务关联文章缺失，属于服务端数据异常。

## 健康检查

### `GET /api/health`

权限要求：无需登录。

成功响应：

```json
{
  "status": "ok",
  "service": "ai-article-creator-api",
  "version": "0.1.0"
}
```

TypeScript 类型建议：

```ts
interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
}
```

## 创建文章创作任务

### `POST /api/articles/runs`

权限要求：需要登录，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "audience": "中文自媒体读者",
  "tone": "专业但易懂",
  "target_platform": "wechat_longform",
  "expected_length": 3000,
  "visual_preference": ["pexels", "mermaid", "iconify"]
}
```

字段规则：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `topic` | string | 是 | 无 | 选题，长度 2 到 200。 |
| `audience` | string/null | 否 | `null` | 目标读者，最长 120。 |
| `tone` | string/null | 否 | `null` | 语气风格，最长 80。 |
| `target_platform` | string | 否 | `wechat_longform` | 目标平台，最长 64。 |
| `expected_length` | number | 否 | `3000` | 期望字数，范围 500 到 10000。 |
| `visual_preference` | string[] | 否 | `[]` | 可选值：`pexels`、`nano_banana`、`mermaid`、`iconify`、`bing_meme`、`giphy`、`svg`。`giphy` 为兼容旧值，后端会归一到表情包搜索能力。 |

成功响应：`201 Created`

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "created",
  "events_url": "/api/articles/runs/run_123/events"
}
```

行为说明：

- 接口会创建 `articles` 和 `article_runs` 记录。
- 创建前会检查当前用户状态、会员权益和文章生成配额。
- 创建成功会扣减 `article_generation` 配额并写入 `quota_transactions`。
- 当前任务初始状态为 `created`。
- 同步写入一条 `run.created` 事件到 `article_run_events`，供 SSE 回放。

TypeScript 类型建议：

```ts
type VisualStrategy =
  | "pexels"
  | "nano_banana"
  | "mermaid"
  | "iconify"
  | "bing_meme"
  | "giphy"
  | "svg";

interface ArticleRunCreateRequest {
  topic: string;
  audience?: string | null;
  tone?: string | null;
  target_platform?: string;
  expected_length?: number;
  visual_preference?: VisualStrategy[];
}

interface ArticleRunCreatedResponse {
  run_id: string;
  article_id: string;
  status: "created";
  events_url: string;
}
```

## 获取创作任务详情

### `GET /api/articles/runs/{run_id}`

权限要求：需要登录且只能访问自己的任务。

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "topic": "AI 如何改变个人知识管理",
  "title": null,
  "status": "created",
  "input": {
    "topic": "AI 如何改变个人知识管理",
    "expected_length": 3000,
    "visual_preference": ["pexels", "mermaid"]
  },
  "selected_title": null,
  "approved_outline": null,
  "started_at": null,
  "completed_at": null,
  "created_at": "2026-05-18T22:00:00Z",
  "updated_at": "2026-05-18T22:00:00Z",
  "error_code": null,
  "error_message": null
}
```

错误响应：

- `404 run_not_found`：任务不存在或无权访问。

## 取消创作任务

### `POST /api/articles/runs/{run_id}/cancel`

权限要求：需要登录，且需要 `X-CSRF-Token`，只能取消自己的任务。

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "cancelled"
}
```

行为说明：

- 对已取消任务重复调用保持幂等，仍返回 `cancelled`。
- 已完成任务当前不允许取消，会返回 `409 invalid_run_state`。
- 成功取消后写入 `run.cancelled` 事件。

## 提交标题确认结果

### `POST /api/articles/runs/{run_id}/resume-title`

权限要求：需要登录，且需要 `X-CSRF-Token`，只能恢复自己的任务。

请求体：

```json
{
  "selected_title": "AI 如何重塑个人知识管理",
  "source_candidate_id": "title_3",
  "user_edited": true,
  "feedback": "希望更强调行动价值"
}
```

字段规则：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `selected_title` | string | 是 | 无 | 用户确认后的标题，长度 2 到 200。 |
| `source_candidate_id` | string/null | 否 | `null` | 来源候选标题 ID。 |
| `user_edited` | boolean | 否 | `false` | 是否由用户编辑过。 |
| `feedback` | string/null | 否 | `null` | 用户反馈，最长 1000。 |

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "running"
}
```

错误响应：

- `409 invalid_run_state`：当前任务不是 `waiting_title`。

## 提交大纲确认结果

### `POST /api/articles/runs/{run_id}/resume-outline`

权限要求：需要登录，且需要 `X-CSRF-Token`，只能恢复自己的任务。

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

字段规则：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `outline` | object[] | 是 | 无 | 至少 1 项，最多 30 项。 |
| `outline[].title` | string | 是 | 无 | 章节标题，最长 120。 |
| `outline[].goal` | string/null | 否 | `null` | 章节目标，最长 500。 |
| `outline[].expected_words` | number/null | 否 | `null` | 建议字数，范围 50 到 5000。 |
| `feedback` | string/null | 否 | `null` | 用户反馈，最长 1000。 |

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "generating_body"
}
```

错误响应：

- `409 invalid_run_state`：当前任务不是 `waiting_outline`。

## 创作任务事件流

### `GET /api/articles/runs/{run_id}/events`

权限要求：需要登录且只能订阅自己的任务。

响应类型：`text/event-stream`

默认行为仍支持回放数据库中的历史事件并关闭连接。AI 核心创作流程批次已新增 `follow=true` 实时订阅模式和 `Last-Event-ID` 续传语义，详见 `docs/api/ai-core-creation-api.md`。

事件帧示例：

```text
id: 1
event: run.created
data: {"id":"evt_123","run_id":"run_123","event":"run.created","sequence":1,"created_at":"2026-05-18T22:00:00Z","data":{"run_id":"run_123","article_id":"article_123","status":"created"}}
```

TypeScript 类型建议：

```ts
interface RunEvent<T = Record<string, unknown>> {
  id: string;
  run_id: string;
  event: string;
  sequence: number;
  created_at: string;
  data: T;
}
```
