# AI 核心创作流程接口文档

更新时间：2026-05-23

本文档记录 AI 核心创作流程本批次新增和变更的接口行为，覆盖创作任务异步执行、默认 Human-in-the-loop 标题/大纲确认、可选自动创作闭环、SSE 实时事件、文章管理、文章版本读取与保存、AI 编辑助手和素材调整。用户认证、CSRF、会员权益和基础错误结构沿用 `docs/api/user-module-api.md` 与 `docs/api/backend-initial-api.md`。

## 通用权限规则

- 除健康检查外，本文档所有接口都要求登录态。
- 所有文章、创作任务、素材和版本查询都按当前登录用户 `user_id` 隔离。
- 写接口必须携带 `X-CSRF-Token`。
- 普通用户不能访问其他用户的 `article_id`、`run_id` 或 `asset_id`。

## 创作任务创建行为变更

### `POST /api/articles/runs`

权限要求：需要登录，且需要 `X-CSRF-Token`。

本接口只应在创作工作台内由用户显式点击“生成标题和大纲”后调用。首页输入选题和文章库进入编辑页都不能调用本接口；首页只负责携带 `topic` 跳转 `/workspace` 并预填创作表单，文章库“编辑”优先进入 `/workspace/runs/{latest_run_id}` 的创作完成态页面。请求体支持 `hitl_mode` 与 `asset_plan_review`：

- `article_style`：文章风格预设，默认 `default`。用户可以选择 `practical_guide`、`deep_analysis`、`story_insight`、`opinion_column`、`case_review` 或 `light_social`，系统会把风格解析为 `style_profile_snapshot`，并贯穿标题、大纲、正文、配图分析、质量门和最终版本 metadata。
- `hitl_mode=required`：默认行为。创建任务后先生成标题候选并停在 `waiting_title`；用户确认标题后生成大纲并停在 `waiting_outline`；用户确认大纲后才进入正文和素材生成。
- `hitl_mode=auto`：兼容自动闭环调用方。标题和大纲由系统自动选择/确认，worker 会串行执行标题、大纲、正文、配图分析、配图生成和文章版本落库。
- `asset_plan_review=false`：默认行为，配图计划生成后立即进入素材生成。
- `asset_plan_review=true`：正文和配图计划生成后停在 `waiting_asset_plan`，前端可人工调整配图槽、provider、搜索词、提示词、caption 和插入位置，再调用 `resume-asset-plan` 继续生成素材。
- `visual_preference`：必须位于当前会员快照 `allowed_providers` 范围内。免费用户默认只允许 `FREE_ALLOWED_IMAGE_PROVIDERS` 配置中的来源，VIP/admin 可使用 `VIP_ALLOWED_IMAGE_PROVIDERS` 或全部来源；如果请求体包含越权 provider，接口返回 `403 feature_forbidden`，响应会包含 `provider` 和 `required_entitlement`，前端不能只依赖禁用样式做权限控制。

当 `ARTICLE_GENERATION_DISPATCH_MODE=local` 时：

- 创建任务或用户确认后会写入 `run.queued` 事件。
- FastAPI 在响应返回后用后台任务继续执行 `generate_article_run`。
- 本地开发不需要单独启动 arq worker，也能完成默认 `required` 确认流程和显式 `auto` 自动闭环。
- 后台任务仍会使用新的数据库 session，不占用原请求事务。

当 `ARTICLE_GENERATION_DISPATCH_MODE=arq` 时：

- 创建任务成功后会向 Redis/arq 入队 `generate_article_run`。
- arq job id 为 `article-run:{run_id}:{status}:{random}`；每个 HITL 阶段都会使用新的 job id，避免 arq 将确认后的后续阶段误判为重复任务。
- 系统写入 `run.queued` 事件。
- 接口仍快速返回，不等待 AI 生成完成。
- `hitl_mode=required` 时 worker 首次只执行标题生成 Agent，并在生成 `title.candidates.created` 后把任务状态置为 `waiting_title`；`hitl_mode=auto` 时 worker 默认一口气完成 5 个智能体流程。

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
type ArticleStylePreset =
  | "default"
  | "practical_guide"
  | "deep_analysis"
  | "story_insight"
  | "opinion_column"
  | "case_review"
  | "light_social";

interface ArticleRunCreateRequest {
  topic: string;
  audience?: string | null;
  tone?: string | null;
  article_style?: ArticleStylePreset;
  target_platform?: string;
  expected_length?: number;
  visual_preference?: Array<
    "pexels" | "unsplash" | "pixabay" | "openverse" |
    "nano_banana" | "openai_image" |
    "mermaid" | "iconify" |
    "local_meme_template" | "imgflip" | "bing_meme" | "giphy" |
    "svg"
  >;
  hitl_mode?: HitlMode; // 默认 required
  asset_plan_review?: boolean;
}
```

请求示例：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "audience": "中文自媒体读者",
  "tone": null,
  "article_style": "practical_guide",
  "target_platform": "wechat_longform",
  "expected_length": 3000,
  "visual_preference": ["mermaid", "svg"],
  "hitl_mode": "required",
  "asset_plan_review": false
}
```

创建成功后，`GET /api/articles/runs/{run_id}` 的 `input` 会包含：

```json
{
  "article_style": "practical_guide",
  "style_source": "user_selected",
  "style_profile_snapshot": {
    "id": "practical_guide",
    "version": "style_v1",
    "label": "实用方法型"
  }
}
```

新增 SSE 事件：

```text
editorial.style.resolved
```

典型事件数据：

```json
{
  "run_id": "run_123",
  "id": "practical_guide",
  "article_style": "practical_guide",
  "version": "style_v1",
  "style_version": "style_v1",
  "label": "实用方法型",
  "style_label": "实用方法型",
  "source": "user_selected",
  "style_source": "user_selected"
}
```

最终 `ArticleVersion.content_json.editorial_style` 会保存本次文章版本使用的风格摘要，便于编辑器展示、历史追踪和后续多风格版本对比。

常见错误：

- `401 unauthenticated`：未登录或 session 无效。
- `403 csrf_invalid`：缺少或错误的 CSRF token。
- `403 feature_forbidden`：`visual_preference` 中包含当前会员不可用的 provider，例如免费用户直接提交 `unsplash`。
- `422 validation_error`：请求体字段类型、长度或枚举值不合法。
- `429 membership_concurrent_run_limit`：当前同时进行的创作任务达到会员并发上限。

## Human-in-the-loop 确认接口

以下两个接口只在创建任务时传入 `hitl_mode=required`，并且任务已经进入对应等待状态时使用。当前前端工作台默认走 `required`，所以用户需要先确认标题和大纲，再开始正文与配图生成。显式 `hitl_mode=auto` 的任务会自动确认标题和大纲，不需要前端调用确认接口。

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

### `POST /api/articles/runs/{run_id}/resume-asset-plan`

权限要求：需要登录、只能操作自己的任务，且需要 `X-CSRF-Token`。

状态要求：任务必须处于 `waiting_asset_plan`。如果当前状态不是 `waiting_asset_plan`，返回 `409 invalid_run_state`。

请求体：

```json
{
  "decision": "approve",
  "slots": [
    {
      "slot_id": "asset_slot_1_pexels",
      "enabled": true,
      "section_id": "section_1",
      "target_block_id": "section_1_p1",
      "paragraph_index": 1,
      "anchor_hash": "a1b2c3",
      "paragraph_excerpt": "AI 帮助创作者把资料转化为行动。",
      "visual_intent": "展示 AI 写作工作流从资料到行动的过程",
      "visual_type": "real_photo",
      "placement_kind": "inline",
      "insertion_rule": "after_paragraph",
      "search_queries": ["AI writing workflow workspace"],
      "generation_prompt": "展示 AI 图文创作工作流的现代办公场景",
      "negative_prompt": "不要出现夸张科幻元素",
      "alt_text": "AI 图文创作工作流",
      "caption": "从选题到配图的协作流程",
      "provider_preference": ["pexels", "svg"],
      "aspect_ratio": "16:9",
      "must_include": ["workspace"],
      "must_avoid": ["robot face"],
      "priority": 1
    }
  ],
  "feedback": "整体更真实，不要太像宣传海报"
}
```

行为：

- 校验任务归属和状态。
- 校验每个 `target_block_id` 必须来自当前任务的 `body_semantic_blocks`。
- 校验 provider 是否在当前用户会员权益范围内。
- 保存 `approved_asset_plan` 到 `ArticleRun.state_json`。
- 写入 `asset.plan.resumed`、必要时写入 `asset.slot.disabled`。
- 将任务状态切换为 `generating_assets` 并重新派发 worker。

成功响应：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "generating_assets"
}
```

常见错误：

- `409 invalid_run_state`：任务不在 `waiting_asset_plan`。
- `409 asset_plan_missing`：任务缺少正文语义段落或待审配图方案。
- `422 asset_plan_invalid_slot`：配图槽数量超过限制或字段不合法。
- `422 asset_plan_block_not_found`：配图槽绑定的目标段落不存在。
- `403 feature_forbidden`：当前会员不支持某个 provider。

### `POST /api/articles/runs/{run_id}/asset-plan/revise`

权限要求：需要登录、只能操作自己的任务，且需要 `X-CSRF-Token`。

状态要求：任务必须处于 `waiting_asset_plan`。

请求体：

```json
{
  "base_plan_id": "current",
  "instruction": "减少表情包，多用真实图片和流程图",
  "max_slots": 4
}
```

行为：

- 基于当前 `state_json.asset_plan` 生成一份修订后的待审配图方案。
- 当前实现先提供确定性策略：用户要求“真实”时优先调整为 `pexels -> svg`，用户要求减少表情包时把表情包槽降级为 `svg`。
- 写入 `asset.plan.updated` 事件。
- 不直接生成素材，仍需用户调用 `resume-asset-plan`。

成功响应：

```json
{
  "run_id": "run_123",
  "asset_plan": {
    "slots": []
  },
  "change_summary": "已根据用户指令调整待审配图方案。"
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
| `agent.started` | 某个智能体开始执行，包含 `agent_name`、`agent_index`、`log_id` 和 `status=RUNNING`。 |
| `agent.completed` | 某个智能体执行完成，包含 `agent_name`、`agent_index`、`log_id`、`status=SUCCESS` 和 `duration_ms`。 |
| `agent.failed` | 某个智能体执行失败，包含 `agent_name`、`agent_index`、`log_id`、`status=FAILED`、`duration_ms`、`error_code` 和脱敏后的 `error_message`。 |
| `editorial.brief.created` | Editorial Intelligence Layer 已生成文章编辑总纲，包含读者痛点、内容承诺、平台和语气约束。 |
| `title.candidates.created` | 标题候选已生成。 |
| `editorial.title.checked` | 标题质量门完成，包含 `score`、`passed`、`issue_codes`、`repair_suggestions`。 |
| `outline.created` | 大纲已生成。 |
| `editorial.outline.checked` | 大纲质量门完成，检查叙事层次、实例、方法和配图提示。 |
| `body.section.started` | 正文章节开始生成。 |
| `body.delta` | 正文流式片段。 |
| `body.section.completed` | 正文章节生成完成。 |
| `editorial.body.section.checked` | 单节正文质量门完成，包含段落长度、实例、观点、行动建议和修复建议。 |
| `body.completed` | 正文全部生成完成。 |
| `editorial.claims.created` | 已从正文中抽取事实声明账本 `ClaimLedger`，包含高风险事实数量。 |
| `editorial.claims.checked` | 事实声明已完成处理；高风险未处理数量写入 `unresolved_high_risk_count`。 |
| `asset.semantic_blocks.created` | 正文语义段落锚点已解析完成，包含 `block_count` 和 `section_count`。 |
| `asset.plan.created` | 配图计划已生成。 |
| `editorial.visual.plan.checked` | 配图叙事质量门完成，检查锚点、图片密度、叙事角色、泛图库风险和 caption 关系。 |
| `asset.plan.review_required` | 配图方案等待人工审阅，包含 `slots` 和 `max_slots`。 |
| `asset.plan.updated` | 用户要求 AI 重拟或调整待审配图方案。 |
| `asset.plan.resumed` | 用户确认配图方案，任务继续进入素材生成。 |
| `asset.slot.disabled` | 用户在配图方案审阅中禁用了部分槽位。 |
| `asset.parallel.started` | 并行配图批次开始，包含 `slot_count` 和 `concurrency_limit`。 |
| `asset.parallel.completed` | 并行配图批次完成，包含 `slot_count`、`asset_count`、`failed_count` 和 `concurrency_limit`。 |
| `asset.slot.started` | 某个配图槽开始处理，包含 `slot_id`、`section_id`、`target_block_id` 和 `provider`。 |
| `asset.slot.failed` | 某个配图槽在并发执行中失败或被跳过，包含 `slot_id`、`error_code` 和可选 `error_message`。 |
| `asset.strategy.decided` | 多来源配图策略器已完成 provider 决策，包含 `selected_provider`、`fallback_chain` 和 `reason`。 |
| `asset.policy.loaded` | 当前配图槽已加载 provider/fallback 策略，包含 `visual_type` 和最终 `fallback_chain`。 |
| `asset.provider.started` | 开始尝试某个 provider，包含 `slot_id`、`provider` 和 `attempt_index`。 |
| `asset.provider.failed` | 某个 provider 采集、生成或持久化失败，包含 `error_code` 和后续 fallback。 |
| `asset.provider.fallback` | 当前 provider 失败或低匹配后切换到下一个 provider。 |
| `asset.candidates.created` | 某个配图槽候选素材已生成，包含 `provider`、`requested_provider` 和 `count`。 |
| `asset.candidates.scored` | 某个配图槽候选素材已完成匹配评分，包含 `best_score`、`passed` 和 `candidate_id`。 |
| `asset.candidate.rejected` | 某个候选因低匹配、质量门、版权、安全或重复被拒绝。 |
| `asset.quality.checked` | 最终候选已完成图文质量门检查，包含 `score`、`passed`、`action` 和拒绝/通过原因。 |
| `asset.vision.checked` | 最终候选已完成视觉内容校验，包含 `required_entities_present`、`forbidden_entities_absent`、`story_role_match` 和 `score`。 |
| `asset.slot.skipped` | 某个配图槽因低匹配、无候选或 provider 失败被跳过。 |
| `asset.persistence.retried` | 真实图库候选下载失败后，系统已按评分顺序尝试下一个候选，包含 `slot_id`、最终 `selected_candidate_id` 和 `error_count`。 |
| `asset.storage.started` | 最终素材开始写入统一存储，包含 `provider` 和 `content_type`。 |
| `asset.storage.completed` | 最终素材已写入本地存储或腾讯云 COS，包含 `storage_backend` 和 `storage_url`。 |
| `asset.completed` | 某个素材已生成或持久化，包含 `provider`、`asset_type`、`storage_url`、`alt_text`、`caption`、`target_block_id`、`match_score`、`selected_reason`、`storage_backend` 和分层 `metadata`。 |
| `asset.placement.completed` | 某个素材已根据正文锚点插入目标段落之后。 |
| `asset.all_completed` | 所有素材处理完成，包含 `asset_count` 和 `skipped_count`。 |
| `article.version.created` | 文章版本已创建。 |
| `editorial.final.checked` | 标题、大纲、正文、事实和图片的最终质量汇总完成，包含各维度分数和阻断问题。 |
| `editorial.repair.started` | 某阶段质量门未通过，系统记录一次自动修复建议或降级处理。 |
| `editorial.repair.completed` | 修复建议已写入 `repair_history`。 |
| `editorial.review_required` | 自动修复次数耗尽或问题需要人工审阅。 |
| `run.completed` | 创作任务完成。 |
| `run.failed` | 创作任务失败。 |
| `run.cancelled` | 创作任务取消。 |

Editorial Intelligence Layer 的中间状态会写入 `ArticleRun.state_json`，前端通常不直接依赖该字段，但后端排障和后续管理端可读取：

```json
{
  "editorial_brief": {},
  "reader_journey_plan": {},
  "title_result": {
    "candidates": [
      {
        "pain_point": "信息越收藏越多，却很难转化成行动。",
        "suspense_hook": "为什么同样使用 AI，有人只是整理资料，有人已经开始行动？",
        "promise": "给读者一套把资料转成下一步行动的方法。",
        "clickbait_risk": "low"
      }
    ]
  },
  "outline_result": {
    "outline": [
      {
        "pacing": "用日常经历快速切入，再抛出核心矛盾。",
        "reader_emotion": "被理解、放松警惕",
        "example_seed": "晚上收藏十几篇文章，第二天却不知道先做什么。",
        "fact_need": "可引用信息过载或知识工作效率相关背景。",
        "image_role": "scene"
      }
    ]
  },
  "title_quality_report": {},
  "outline_quality_report": {},
  "body_quality_report": {},
  "claim_ledger": {},
  "visual_narrative_report": {},
  "final_editorial_quality_report": {},
  "prompt_versions": {},
  "agent_audit": {
    "title_agent": {
      "agent_name": "title_agent",
      "prompt_version": "title_agent_v1",
      "prompt_hash": "sha256:...",
      "schema_name": "TitleResult",
      "schema_version": "v1",
      "model": "deepseek-v4-flash",
      "provider": "deepseek",
      "temperature": 0.4,
      "transport_retries": 1,
      "semantic_retries": 2,
      "finish_reason": "completed"
    }
  },
  "repair_history": []
}
```

`prompt_version` 对应后端 `backend/app/ai/prompts/*_v1.md` 模板文件；`prompt_hash` 用于在质量回归或线上排障时确认本次运行使用的是哪一版提示词契约。

## 智能体执行日志接口

### `GET /api/articles/runs/{run_id}/agent-logs`

按创作任务查询 5 个主智能体的结构化执行日志。该接口用于工作台耗时展示、任务详情排障和管理后台查看。

权限要求：

- 必须登录。
- 普通用户只能查询自己的任务。
- 管理员可以查询任意任务。
- 默认不返回内部 prompt、结构化 input/output payload。即使管理员传 `include_payload=true`，返回内容也已经过服务端脱敏和截断。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_payload` | boolean | 否 | `false` | 是否返回 `prompt`、`input_data`、`output_data` 和 `metadata_json`。普通用户不会返回内部 prompt。 |
| `status` | string | 否 | 无 | 可选 `RUNNING`、`SUCCESS`、`FAILED`。 |
| `agent_name` | string | 否 | 无 | 可按 `title_agent`、`outline_agent`、`body_agent`、`asset_analysis_agent`、`asset_generation_agent` 过滤。 |

成功响应示例：

```json
{
  "run_id": "run_123",
  "summary": {
    "total_agents": 5,
    "running_count": 0,
    "success_count": 5,
    "failed_count": 0,
    "total_duration_ms": 128000,
    "slowest_agent": "body_agent",
    "first_started_at": "2026-05-22T10:00:00Z",
    "last_finished_at": "2026-05-22T10:02:08Z"
  },
  "items": [
    {
      "id": "aglog_123",
      "run_id": "run_123",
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
      "output_summary": "推荐标题",
      "prompt_tokens": null,
      "completion_tokens": null,
      "cost_usd": null,
      "error_code": null,
      "error_message": null,
      "created_at": "2026-05-22T10:00:00Z",
      "updated_at": "2026-05-22T10:00:03Z"
    }
  ]
}
```

错误响应：

| HTTP | `code` | 说明 |
| --- | --- | --- |
| 401 | `unauthenticated` | 未登录。 |
| 404 | `run_not_found` | 任务不存在或无权访问。 |
| 422 | FastAPI validation error | 查询参数类型非法。 |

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

## 管理端智能体统计接口

### `GET /api/admin/agent-metrics`

按时间窗口统计智能体执行次数、成功率、失败率、耗时、token、成本和错误分布。该接口使用 Redis cache-aside 缓存，默认缓存 1 小时；`refresh=true` 可以绕过缓存重新计算。

权限要求：

- 仅管理员可访问。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `from` | datetime | 否 | 最近 24 小时 | 统计开始时间。 |
| `to` | datetime | 否 | 当前时间 | 统计结束时间。 |
| `agent_name` | string | 否 | 无 | 只统计某个智能体。 |
| `status` | string | 否 | 无 | 可选 `RUNNING`、`SUCCESS`、`FAILED`。 |
| `granularity` | string | 否 | `none` | 预留参数，可选 `none`、`hour`、`day`。 |
| `refresh` | boolean | 否 | `false` | 是否跳过 Redis 缓存并重新聚合。 |

成功响应示例：

```json
{
  "window": {
    "from": "2026-05-22T09:00:00Z",
    "to": "2026-05-22T11:00:00Z",
    "cache_hit": false,
    "cache_ttl_seconds": 3600,
    "cache_unavailable": false
  },
  "overall": {
    "execution_count": 2,
    "success_count": 1,
    "failed_count": 1,
    "success_rate": 0.5,
    "failure_rate": 0.5,
    "avg_duration_ms": 3500,
    "max_duration_ms": 5000,
    "total_duration_ms": 7000,
    "prompt_tokens": 400,
    "completion_tokens": 40,
    "cost_usd": "0.003000"
  },
  "by_agent": [
    {
      "agent_name": "body_agent",
      "execution_count": 1,
      "success_count": 0,
      "failed_count": 1,
      "success_rate": 0,
      "avg_duration_ms": 5000,
      "max_duration_ms": 5000,
      "cost_usd": "0.002000"
    }
  ],
  "errors": [
    {
      "agent_name": "body_agent",
      "error_code": "model_timeout",
      "count": 1
    }
  ]
}
```

错误响应：

| HTTP | `code` | 说明 |
| --- | --- | --- |
| 401 | `unauthenticated` | 未登录。 |
| 403 | `forbidden` | 当前账号不是管理员。 |
| 422 | FastAPI validation error | 时间范围或参数类型非法。 |

## 文章管理接口

### `GET /api/articles`

权限要求：需要登录，只返回当前用户的文章。

查询参数：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `status` | string/null | 否 | `null` | 可选：`draft`、`generating`、`completed`、`archived`；不传时默认不返回已归档文章。 |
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
      "latest_run_status": "completed",
      "display_status": "已完成",
      "progress_percent": 100,
      "action_kind": "edit",
      "asset_count": 1,
      "updated_at": "2026-05-19T10:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

特殊行为：

- 文章执行删除操作后会进入 `archived` 状态；默认文章库列表不会返回已归档文章。
- 如需查看已删除/已归档文章，可显式传入 `status=archived`。
- 列表状态由文章自身状态和最新创作任务状态共同派生：
  - `waiting_title`：展示“待选标题”，操作为“继续选择”，进入 `/workspace/runs/{run_id}`。
  - `waiting_outline`：展示“待定大纲”，操作为“继续选择”，进入 `/workspace/runs/{run_id}`。
  - `generating_body`、`waiting_asset_plan`、`generating_assets`、`running`：展示生成中阶段，操作为“进度”，进入 `/workspace/runs/{run_id}`。
  - `completed`：展示“已完成”，操作为“编辑”，优先进入 `/workspace/runs/{latest_run_id}`；缺少 `latest_run_id` 时兜底进入 `/workspace/articles/{article_id}`。
  - `failed`：展示“生成失败”，操作为“查看问题”，进入 `/workspace/runs/{run_id}`。

TypeScript 类型建议：

```ts
type ArticleStatus = "draft" | "generating" | "completed" | "archived";
type ArticleRunStatus =
  | "created"
  | "running"
  | "waiting_title"
  | "waiting_outline"
  | "generating_body"
  | "waiting_asset_plan"
  | "generating_assets"
  | "completed"
  | "failed"
  | "cancelled";
type ArticleListActionKind =
  | "continue_title"
  | "continue_outline"
  | "view_progress"
  | "view_failed"
  | "view_cancelled"
  | "edit";

interface ArticleListItem {
  id: string;
  title: string | null;
  topic: string;
  status: ArticleStatus;
  current_version_id: string | null;
  latest_run_id: string | null;
  latest_run_status: ArticleRunStatus | null;
  display_status: string;
  progress_percent: number | null;
  action_kind: ArticleListActionKind;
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
  "latest_run_status": "completed",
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

### `POST /api/articles/{article_id}/versions`

权限要求：需要登录，且需要 `X-CSRF-Token`。只能为当前登录用户自己的文章保存新版本。

用途：创作工作台完成态编辑器保存用户手动调整后的完整图文文章。该接口不重新执行 AI 生成流程，只基于当前文章版本创建一个新的 `ArticleVersion`，并更新 `Article.current_version_id`。

请求体：

```json
{
  "base_version_id": "version_123",
  "title": "修改后的文章标题",
  "content_markdown": "# 修改后的文章标题\n\n修改后的正文",
  "content_json": {
    "type": "document",
    "markdown": "# 修改后的文章标题"
  },
  "save_reason": "manual_edit"
}
```

字段规则：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `base_version_id` | string | 是 | 用户开始编辑时基于的版本 id，长度 1 到 40。必须等于文章当前版本。 |
| `title` | string/null | 否 | 新文章标题，长度 1 到 255。传入时会同步更新 `Article.title` 和新版本标题。 |
| `content_markdown` | string | 是 | 保存后的 Markdown 正文，不能为空。 |
| `content_json` | object/null | 否 | 编辑器结构化内容。为空时后端保存为 `{ "type": "markdown", "markdown": content_markdown }` 兼容结构。 |
| `save_reason` | enum | 否 | 保存来源，当前前端手动保存使用 `manual_edit`；兼容值包括 `ai_assistant`、`asset_revision`、`autosave`。 |

成功响应：

```json
{
  "article_id": "article_123",
  "version_id": "version_456",
  "version_no": 2,
  "status": "completed"
}
```

错误响应：

- `404 article_not_found`：文章不存在或当前用户无权访问。
- `404 article_version_not_found`：`base_version_id` 对应版本不存在或不属于当前文章。
- `409 version_conflict`：`base_version_id` 已不是文章当前版本。响应会包含 `current_version_id`，前端应刷新文章后再让用户确认是否继续编辑。
- `422`：请求字段不合法，例如正文为空、标题为空字符串或 `save_reason` 不在允许范围内。

TypeScript 类型建议：

```ts
interface ArticleVersionCreateRequest {
  base_version_id: string
  title?: string | null
  content_markdown: string
  content_json?: Record<string, unknown> | null
  save_reason: 'manual_edit' | 'ai_assistant' | 'asset_revision' | 'autosave'
}

interface ArticleVersionCreatedResponse {
  article_id: string
  version_id: string
  version_no: number
  status: 'draft' | 'completed' | 'exporting'
}
```

前端特殊行为：

- 创作工作台完成态加载 `Article.current_version` 后，应把当前 `current_version_id` 作为 `base_version_id`。
- 如果保存返回 `409 version_conflict`，不要覆盖页面内容；应提示用户刷新或基于最新版本重新保存。
- 该接口只保存文章版本，不修改素材文件；图片替换、重生成或移除仍使用素材调整接口。

### `GET /api/articles/{article_id}/assets`

权限要求：需要登录，只能访问自己的文章素材。

返回文章当前生效素材列表，按创建时间倒序排列。素材查询必须同时校验 `article_id` 归属和素材 `user_id`，不能通过素材记录访问其他用户资源。已经通过素材调整接口 `detach` 移除，或被 `replace_search` / `regenerate` 新素材替换的旧素材，会保留在数据库和 `asset_revisions` 审计记录中，但不会继续出现在本列表里。

素材响应现在会返回正文内联位置信息。前端应优先使用 `section_id`、`target_block_id`、`paragraph_index`、`match_score` 和 `selected_reason` 展示图片所属段落和匹配证据；完整调试信息仍保存在 `metadata` 中。

`storage_url` 由统一素材存储层返回：

- `ASSET_STORAGE_BACKEND=local` 时返回 `/generated-assets/{run_id}/{slot_id}-{provider}-{asset_id}.{ext}`。
- `ASSET_STORAGE_BACKEND=tencent_cos` 时返回 `COS_PUBLIC_BASE_URL` 或 COS 公网 URL。
- Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、本地表情包模板、Imgflip、GIPHY、Bing 表情包搜索和 SVG 概念图都会先生成最终 payload，再统一写入 storage。
- 系统只上传最终选中的素材，不上传全部候选。
- Provider 失败、低匹配、质量门不通过、下载失败或缺少配置时，会按 `ImageServiceStrategy` 的 `fallback_chain` 尝试下一个 provider。
- 真实照片和原创位图槽位现在执行“真实优先、SVG 受限”策略：当槽位 `image_role` 为 `entity_photo`、`real_scene`、`hero_cover`，或 `concreteness_level` 为 `specific_entity`、`specific_scene` 时，策略层会移除 `svg` fallback，并在 `skipped_providers` 中记录 `svg_not_allowed_for_slot`。如果所有真实图库或 AI 位图 provider 都不可用，生成阶段返回 `provider=skip_slot` 的跳过结果，不创建素材文件、不插入正文图片。
- `IMAGE_FALLBACK_POLICY_CONFIG` 可按 `visual_type` 配置独立降级链；配置存在时覆盖模型返回的 provider 偏好。
- `IMAGE_PROVIDER_POLICY_CONFIG` 可控制 provider 启用状态、必需配置和成本层级。
- `nano_banana` 会在策略层检查 `ai_image_generation` 权益和剩余额度；普通限额用户额度为 0 时自动跳过并 fallback，`membership.unlimited_usage=true` 的 admin / VIP 上下文不会被 0 配额快照误判为耗尽。
- `openai_image` 使用 `OPENAI_API_KEY` 和 `OPENAI_IMAGE_MODEL`，同样检查 `ai_image_generation` 权益和额度。
- Openverse 真实搜索会先使用段落/槽位查询词；如果长查询无候选，会追加 `knowledge management`、`team knowledge base`、`workflow`、`office collaboration`、`productivity workspace` 等语义降级查询，避免开放素材源因过窄 query 直接失效。
- `mermaid` 在真实模式下会检查 `MERMAID_CLI_PATH` 是否可执行；CLI 不可用时自动跳过并 fallback。
- Mermaid 可根据 `provider_constraints.render_options.output_format` 输出 `svg`、`png` 或 `pdf`；未指定时使用 `MERMAID_DEFAULT_OUTPUT_FORMAT`。真实 SVG 渲染会通过临时 `configFile` 写入 `htmlLabels=false` 和 `securityLevel=strict`，避免 Mermaid CLI 生成 `foreignObject` 后被 SVG 安全门拒绝。
- 本地表情包模板、Imgflip、GIPHY 和 Bing 表情包只在配图槽 `intent_tags` 或段落/标题/提示词明确包含表情包、meme、reaction、emoji、幽默、吐槽、玩笑、梗图等社交幽默意图时参与最终 provider 决策。仅因为用户在“全部图片来源”中勾选了表情包来源，不会把严肃段落强制插入表情包；策略会记录 `skipped_providers.reason=meme_intent_missing` 并回退到 `svg` 或后续安全 provider。
- 外部下载的图库 / 表情包素材必须返回受支持图片 MIME，目前支持 `image/jpeg`、`image/png`、`image/webp` 和 `image/gif`；`text/html` 等响应会被拒绝并触发候选重试或 provider fallback。
- Iconify 真实模式不会把裸图标直接插入正文，而是先清洗 SVG，再生成带标题、段落意图和来源 metadata 的统一图标卡片 SVG。
- SVG 概念图在真实模式下会优先调用 `DEEPSEEK_MODEL_FAST` 生成与段落内容、配图意图、标题和关键词一致的原创 SVG 代码；提示词禁止使用 emoji、Unicode 图标或字符画，服务层也会剥离 emoji 符号，修复文本节点里的裸 `<` / `&`，再通过 XML parser 校验 SVG 根节点，并继续经过 SVG 安全规则和大小限制校验。模型不可用、返回非 SVG 或命中安全拦截时，才降级为本地安全 SVG fallback；本地 fallback 会对标题、配图意图和段落摘要做多行 `<tspan>` 换行，避免长中文文本横向溢出。AI 生成成功时，素材 metadata 会包含 `persistence_status=ai_svg_generated`、`generation_mode=ai_svg`、`ai_model` 和 `design_summary`。SVG 只适合 `diagram`、`chart`、`concept_svg`、`icon` 等结构化表达槽位；真实实体、真实场景和原创位图槽位默认不允许使用 SVG 冒充。
- `metadata.attribution` 保存来源、作者、授权策略和署名要求；`metadata.quality_gate` 保存图文质量门分数、原因和动作；`metadata.derivatives.original` 保存最终入库原始素材。
- 跳过低相关素材时，工作流会在 `asset_results` 中保留一条 `provider=skip_slot`、`asset_type=skipped` 的展示结果。其 `metadata.action` 为 `skip_slot`，`metadata.user_visible_message` 会说明“已跳过以避免错图”，`metadata.strategy.attempted_providers` 记录尝试过的 provider，`metadata.quality_gate.vision.generic_stock_risk` 可供前端展示低相关或泛图库风险。

前端本地开发需要代理 `/generated-assets` 到后端；生产环境需要保证该路径由 API 服务或同域静态服务托管。

成功响应：

```json
[
  {
    "id": "asset_123",
    "article_id": "article_123",
    "run_id": "run_123",
    "provider": "mermaid",
    "asset_type": "diagram",
    "title": "知识管理行动闭环",
    "prompt": "展示输入、整理、行动三步流程",
    "source_url": null,
    "storage_url": "/generated-assets/run_123/asset_slot_1-mermaid-asset_123.svg",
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
      "persistence_status": "mermaid_rendered",
      "slot": {
        "slot_id": "asset_slot_1",
        "section_id": "section_1",
        "target_block_id": "section_1_p1",
        "paragraph_index": 1,
        "anchor_hash": "a8f2c91e",
        "placement_kind": "inline",
        "insertion_rule": "after_paragraph",
        "visual_type": "diagram",
        "visual_intent": "围绕段落内容配图",
        "paragraph_excerpt": "AI 让知识管理从信息堆积转向行动闭环。",
        "style_preset": "实用方法型"
      },
      "strategy": {
        "selected_provider": "mermaid",
        "fallback_chain": ["mermaid", "svg"],
        "decision_reason": "段落包含流程、结构或步骤说明，优先使用 Mermaid 图表。",
        "failures": []
      },
      "candidate": {
        "selected_candidate_id": "mermaid_asset_slot_1",
        "candidate_count": 1,
        "match_score": 86,
        "selected_reason": "候选素材与段落意图匹配，综合评分 86。"
      },
      "provider": {
        "provider": "mermaid",
        "asset_type": "diagram",
        "source_url": null,
        "author_name": null,
        "author_url": null,
        "model": null,
        "mermaid_source": "flowchart TD\n    A[输入] --> B[处理]\n    B --> C[输出]\n",
        "diagram_type": "flowchart",
        "render_options": {
          "output_format": "png",
          "theme": "neutral",
          "background": "transparent",
          "render_for": "editor"
        },
        "persistence_status": "mermaid_rendered"
      },
      "storage": {
        "backend": "local",
        "key": "run_123/asset_slot_1-mermaid-asset_123.png",
        "content_type": "image/png",
        "size_bytes": 2048,
        "checksum_sha256": "..."
      },
      "policy": {
        "provider_policy_version": "v1",
        "fallback_policy_version": "v1",
        "selected_chain": ["mermaid", "svg"],
        "failure_aware_actions": []
      },
      "attribution": {
        "provider": "mermaid",
        "source_url": null,
        "author_name": null,
        "author_url": null,
        "license_title": null,
        "license_url": null,
        "attribution_required": false,
        "verification_status": "unknown"
      },
      "derivatives": {
        "original": {
          "url": "/generated-assets/run_123/asset_slot_1-mermaid-asset_123.png",
          "content_type": "image/png",
          "size_bytes": 2048
        }
      },
      "quality_gate": {
        "passed": true,
        "score": 86,
        "reasons": ["段落核心实体匹配", "授权信息可接受"],
        "action": "accept",
        "vision": {
          "passed": true,
          "score": 82,
          "required_entities_present": true,
          "forbidden_entities_absent": true,
          "story_role_match": true,
          "watermark_or_text_risk": "low",
          "action": "accept",
          "reasons": ["视觉内容符合叙事角色"]
        }
      },
      "safety": {
        "sanitized": true,
        "risk_flags": [],
        "safe_search": null
      }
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

### `GET /api/articles/{article_id}/asset-package`

权限要求：需要登录，只能下载自己的文章素材包。

将当前文章的生效素材图片打包为 ZIP 文件返回，供编辑页顶部“素材包”按钮下载。接口会复用 `GET /api/articles/{article_id}/assets` 的有效素材过滤规则：已 `detach` 或已被 `replace_search` / `regenerate` 新素材替换的旧素材不会进入压缩包。

打包规则：

- 仅打包有 `storage_url` 的当前生效素材。
- `storage_url` 指向本地 `/generated-assets/...` 时，后端会从 `GENERATED_ASSETS_DIR` 解析真实文件并写入 ZIP。
- `storage_url` 指向 `http` / `https` 时，后端会下载远程图片内容并写入 ZIP；上游返回非图片内容、空响应或失败状态时返回错误。
- ZIP 内文件位于 `images/` 目录，命名格式为 `序号-素材标题.扩展名`，例如 `images/01-知识管理行动闭环.svg`。
- 下载文件名使用文章标题或选题生成，格式为 `{文章名}-素材包.zip`。
- 该接口是只读下载接口，不需要 `X-CSRF-Token`。

成功响应：

- HTTP 状态码：`200`
- `Content-Type: application/zip`
- `Content-Disposition: attachment; filename="..."; filename*=UTF-8''...`
- Body：ZIP 二进制内容。

错误响应：

- `404 article_not_found`：文章不存在或当前用户无权访问。
- `404 asset_package_empty`：当前文章没有可下载的生效素材。
- `404 asset_package_asset_missing`：素材记录存在，但本地素材文件不存在。
- `422 asset_package_unsupported_url`：素材地址既不是本地生成素材路径，也不是可下载的 `http` / `https` URL。
- `502 asset_package_download_failed`：远程图片下载失败、上游返回错误、返回空内容或返回非图片内容。

TypeScript 类型建议：

```ts
async function downloadArticleAssetPackage(articleId: string): Promise<Blob> {
  // GET /api/articles/{article_id}/asset-package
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

## AI 编辑助手接口

### `POST /api/articles/{article_id}/assistant-actions`

权限要求：需要登录、只能操作自己的文章，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "version_id": "version_123",
  "action": "optimize",
  "selection": {
    "text": "真正稀缺的已经不是信息，而是把信息转化为行动的能力。",
    "block_ids": ["block_1"],
    "anchor_hash": "block_1",
    "start_offset": 0,
    "end_offset": 24
  },
  "instruction": "帮我优化这段内容，让表达更自然但不要改变事实",
  "tone": "professional",
  "output_mode": "suggestion"
}
```

字段规则：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `version_id` | string/null | 否 | 建议绑定的文章版本。为空时表示当前文章暂无正式版本或使用前端当前内容。 |
| `action` | enum | 是 | 支持 `optimize`、`rewrite`、`expand`、`shorten`、`change_tone`、`make_title`、`improve_intro`、`improve_conclusion`、`custom`。 |
| `selection.text` | string | 是 | 用户选中的文本，长度 1 到 5000。 |
| `selection.block_ids` | string[] | 否 | 前端选中的 block id。 |
| `instruction` | string/null | 否 | 用户补充指令，最多 1000 字。 |
| `tone` | string/null | 否 | 语气要求。 |

成功响应：

```json
{
  "suggestion_id": "assist_123",
  "article_id": "article_123",
  "version_id": "version_123",
  "action": "optimize",
  "status": "ready",
  "original_text": "真正稀缺的已经不是信息，而是把信息转化为行动的能力。",
  "suggested_text": "真正重要的不是占有更多信息，而是把信息转化为可执行的行动。",
  "change_summary": "优化表达清晰度，并保留原始事实和观点。",
  "patch": {
    "operation": "replace_selection",
    "block_ids": ["block_1"],
    "anchor_hash": "block_1"
  },
  "risk_flags": [],
  "usage": {
    "model": "local-assistant-fallback",
    "input_tokens": 24,
    "output_tokens": 40
  }
}
```

行为说明：

- 当前实现会持久化 `article_assistant_operations` 审计记录。
- 未配置真实模型时使用本地确定性 fallback，方便开发和浏览器验收。
- 该接口只生成建议，不修改文章内容。

### `POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/apply`

权限要求：需要登录、只能操作自己的文章，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "base_version_id": "version_123",
  "content_markdown": "# 新版本\n\n这是接受 AI 建议后的正文。",
  "content_json": {
    "type": "markdown",
    "markdown": "# 新版本\n\n这是接受 AI 建议后的正文。"
  }
}
```

行为说明：

- 校验建议仍处于 `ready`。
- 校验 `base_version_id` 与建议生成时绑定的基准版本一致，避免覆盖并发编辑。
- 创建新的 `ArticleVersion`，更新 `Article.current_version_id`。
- 将 `article_assistant_operations.status` 更新为 `applied`。

成功响应：

```json
{
  "article_id": "article_123",
  "version_id": "version_456",
  "version_no": 3,
  "status": "completed"
}
```

### `POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/reject`

权限要求：需要登录、只能操作自己的文章，且需要 `X-CSRF-Token`。

行为说明：把未应用的建议标记为 `rejected`，不创建新版本。

## 素材调整接口

### `POST /api/assets/{asset_id}/revise`

权限要求：需要登录、只能操作自己的素材，且需要 `X-CSRF-Token`。

请求体：

```json
{
  "article_id": "article_123",
  "version_id": "version_123",
  "action": "replace_search",
  "instruction": "换成更真实的办公场景",
  "provider_preference": ["svg"],
  "target_block_id": "section_1_p1",
  "paragraph_index": 1,
  "aspect_ratio": "16:9"
}
```

支持动作：

| 动作 | 说明 |
| --- | --- |
| `replace_search` | 重新搜索或生成一张替换素材；无外部 provider 时使用本地 SVG fallback。 |
| `regenerate` | 基于原素材意图重新生成。 |
| `edit_image` | 对平台可编辑素材做图片编辑；第三方图库素材默认拒绝。 |
| `change_provider` | 按 `provider_preference` 切换 provider。 |
| `move` | 更新素材目标段落 metadata。 |
| `detach` | 标记素材从文章中移除；如果能定位当前文章版本，会创建新版本并从 Markdown 中删除图片块和说明文字。 |

行为说明：

- `replace_search`、`regenerate` 和 `change_provider` 会生成新素材；如果 `version_id` 指向当前文章版本，或未传 `version_id` 但文章存在 `current_version_id`，接口会把当前 Markdown 中的旧素材 URL 替换为新素材 URL，创建新的 `ArticleVersion`，并更新 `Article.current_version_id`。
- 素材被替换后，旧素材会写入 `metadata.superseded_by_asset_id`，后续 `GET /api/articles/{article_id}/assets` 只返回新素材。
- `detach` 会写入 `metadata.detached=true`。当接口能定位当前文章版本时，会创建新的 `ArticleVersion`，并从 Markdown 中删除对应图片行及紧随其后的 caption 行。
- 如果当前版本中找不到待调整素材的 `storage_url`，返回 `409 asset_revision_target_missing`，前端应刷新文章和素材后再重试。
- 如果没有可应用的当前版本，`replace_search` / `regenerate` 仍会返回可预览的新素材 revision，但 `status=ready` 且 `version_id=null`；编辑器页面应始终携带当前 `version_id` 以完成直接应用。
- `asset_revision_id` 使用 `assetrev_` 前缀加 32 位随机 hex，长度为 41；前端只应按字符串透传和展示，不要按 40 字符主键长度截断。

会员与用量规则：

- `move` 和 `detach` 只更新素材排版/关联状态，不消耗会员权益。
- `replace_search`、`change_provider` 和 `regenerate` 会按最终目标 provider 校验会员允许范围，并按 provider 记录 `stock_search`、`meme_search` 或 `ai_image_generation` 用量。
- `regenerate` 目标为 `svg`、`mermaid`、`iconify` 等低成本/本地生成来源时，不需要 `ai_image_generation`；目标为 `nano_banana`、`openai_image` 等 AI 生图来源时才需要 `ai_image_generation`。
- `edit_image` 属于图片编辑能力，需要 `ai_image_generation`；第三方图库素材仍禁止直接 `edit_image`。

成功响应：

```json
{
  "asset_revision_id": "assetrev_123",
  "asset_id": "asset_456",
  "article_id": "article_123",
  "version_id": "version_789",
  "status": "applied",
  "preview_url": "/generated-assets/run_123/asset_123_replace_search_rev_abc.svg",
  "caption": "换成更真实的办公场景",
  "metadata": {
    "revision": {
      "source_asset_id": "asset_123",
      "revision_action": "replace_search",
      "revision_instruction": "换成更真实的办公场景",
      "provider": "svg"
    }
  }
}
```

常见错误：

- `404 asset_not_found`：素材不存在或无权访问。
- `404 article_not_found`：文章不存在或无权访问。
- `403 asset_revision_license_restricted`：第三方图库素材不允许直接 AI 二次编辑，应改用重新搜索替换。
- `403 feature_forbidden`：当前用户无权使用目标 provider 或目标 AI 生图能力。
- `409 asset_revision_target_missing`：当前文章版本中找不到这张素材，通常是页面状态已过期或正文图片已被其他版本调整。
- `422`：请求字段不合法。

## AI 与素材配置

新增环境变量：

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | `null` | DeepSeek API key。未配置时使用本地确定性生成器，便于开发验证。 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容 base URL。 |
| `DEEPSEEK_MODEL_FAST` | `deepseek-v4-flash` | 标题、大纲、配图分析和 SVG 概念图生成默认模型。 |
| `DEEPSEEK_MODEL_PRO` | `deepseek-v4-pro` | 正文生成默认模型。 |
| `AI_REQUEST_TIMEOUT_SECONDS` | `120` | 非流式请求超时。 |
| `AI_STREAM_READ_TIMEOUT_SECONDS` | `300` | 流式读取超时预留。 |
| `AI_TRANSPORT_MAX_RETRIES` | `1` | SDK 传输层重试次数。 |
| `AI_SEMANTIC_MAX_RETRIES` | `2` | 结构化语义重试次数预留。 |
| `ARTICLE_GENERATION_DISPATCH_MODE` | `disabled` | `local` 时由 API 进程后台执行；`arq` 时派发独立 worker。 |
| `IMAGE_PROVIDER_POLICY_CONFIG` | `null` | JSON provider 策略配置，可控制 provider 启用状态、必需配置和成本层级。 |
| `IMAGE_FALLBACK_POLICY_CONFIG` | `null` | JSON fallback 策略配置，可按 `visual_type` 指定 `chain`、`high_risk_chain`、`free_user_chain` 和 `premium_user_chain`。 |
| `PEXELS_API_KEY` | `null` | Pexels API key。配置后 `pexels` 配图槽会搜索真实图库图片。 |
| `PEXELS_API_BASE_URL` | `https://api.pexels.com` | Pexels API base URL，测试环境可替换为 mock 服务。 |
| `UNSPLASH_ACCESS_KEY` | `null` | Unsplash API access key。配置后 `unsplash` provider 可用。 |
| `UNSPLASH_API_BASE_URL` | `https://api.unsplash.com` | Unsplash API base URL。 |
| `UNSPLASH_CONTENT_FILTER` | `high` | Unsplash 搜索内容过滤等级。 |
| `UNSPLASH_DOWNLOAD_TRACKING_ENABLED` | `true` | 最终使用 Unsplash 图片时是否触发 `download_location`。 |
| `PIXABAY_API_KEY` | `null` | Pixabay API key。 |
| `PIXABAY_API_BASE_URL` | `https://pixabay.com/api/` | Pixabay API base URL。 |
| `PIXABAY_SAFESEARCH` | `true` | Pixabay 搜索是否启用 safe search。 |
| `OPENVERSE_API_BASE_URL` | `https://api.openverse.org` | Openverse API base URL。 |
| `OPENVERSE_CLIENT_ID` / `OPENVERSE_CLIENT_SECRET` | `null` | Openverse 可选认证配置。 |
| `OPENVERSE_ALLOWED_LICENSES` | `cc0,by,by-sa,pdm` | Openverse 允许自动使用的 license 列表。 |
| `GEMINI_API_KEY` | `null` | Gemini / Nano Banana 图片生成 API key。 |
| `GEMINI_IMAGE_MODEL` | `gemini-2.5-flash-image` | Nano Banana 图片模型名，可按 Google 当前可用模型调整。 |
| `OPENAI_IMAGE_MODEL` | `null` | OpenAI Images provider 使用的模型名；未配置时服务层默认使用当前实现内置图片模型。 |
| `OPENAI_IMAGE_QUALITY` | `medium` | OpenAI Images 质量配置。 |
| `OPENAI_IMAGE_OUTPUT_FORMAT` | `png` | OpenAI Images 输出格式，当前支持 `png`、`jpeg`、`webp`。 |
| `OPENAI_IMAGE_MODERATION` | `auto` | OpenAI Images moderation 策略记录字段。 |
| `ICONIFY_API_BASE_URL` | `https://api.iconify.design` | Iconify 搜索和 SVG API base URL。 |
| `BING_IMAGE_SEARCH_ENDPOINT` | `https://api.bing.microsoft.com/v7.0/images/search` | Bing Image Search API endpoint。 |
| `BING_SEARCH_API_KEY` | `null` | Bing 图片搜索 API key，用于表情包搜索。 |
| `MERMAID_CLI_PATH` | `mmdc` | Mermaid CLI 命令路径。 |
| `MERMAID_RENDER_TIMEOUT_SECONDS` | `20` | Mermaid CLI 渲染超时时间。 |
| `MERMAID_DEFAULT_OUTPUT_FORMAT` | `svg` | Mermaid 默认输出格式。 |
| `MERMAID_PUBLISH_OUTPUT_FORMAT` | `png` | 发布场景 Mermaid 默认输出格式。 |
| `GIPHY_API_KEY` | `null` | GIPHY API key。 |
| `GIPHY_API_BASE_URL` | `https://api.giphy.com/v1` | GIPHY API base URL。 |
| `IMGFLIP_API_BASE_URL` | `https://api.imgflip.com` | Imgflip API base URL。 |
| `IMGFLIP_USERNAME` / `IMGFLIP_PASSWORD` | `null` | Imgflip caption 接口账号配置。 |
| `LOCAL_MEME_TEMPLATE_DIR` | `backend/assets/meme-templates` | 本地精选表情包模板目录。 |
| `ASSET_PROVIDER_MOCK_MODE` | `false` | 本地验证开关。开启后 provider 生成本地可验证 SVG，不调用外部 API。 |
| `ASSET_QUALITY_GATE_ENABLED` | `true` | 是否启用最终图文质量门。 |
| `EDITORIAL_INTELLIGENCE_ENABLED` | `true` | 是否启用文章 Editorial Intelligence Layer。当前实现默认开启，以便生成时同步质量报告和工作台展示。 |
| `EDITORIAL_QUALITY_GATE_ENABLED` | `true` | 是否启用标题、大纲、正文、配图和最终文章质量门。 |
| `EDITORIAL_MAX_REPAIR_ATTEMPTS` | `2` | 单阶段最多记录或触发的自动修复次数。超过后写入 `editorial.review_required`。 |
| `EDITORIAL_CLAIM_CHECK_ENABLED` | `true` | 是否启用 `ClaimLedger` 事实声明抽取与降调处理。 |
| `EDITORIAL_VISION_CHECK_ENABLED` | `true` | 是否启用图片 vision 校验。结构化图、SVG、Mermaid 和 Iconify 会走轻量通过策略，真实照片和 AI 生图会检查实体、禁用元素和叙事角色。 |
| `EDITORIAL_MIN_FINAL_SCORE` | `75` | 最终文章质量门通过分。 |
| `EDITORIAL_PROMPT_VERSION` | `v1` | 当前 editorial prompt/schema 审计版本。 |
| `EDITORIAL_EVAL_MODE` | `disabled` | 本地评估模式，支持 `disabled`、`sample`、`full`。 |
| `AGENT_EXECUTION_LOG_ENABLED` | `true` | 是否启用智能体结构化执行日志。 |
| `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED` | `true` | 是否记录脱敏后的结构化 input/output payload。 |
| `AGENT_EXECUTION_LOG_PROMPT_ENABLED` | `true` | 是否记录脱敏和截断后的 prompt。 |
| `AGENT_EXECUTION_LOG_MAX_PROMPT_BYTES` | `20480` | 单条日志 prompt 最大字节数，超出后截断。 |
| `AGENT_EXECUTION_LOG_MAX_JSON_BYTES` | `65536` | 单条日志 JSON payload 最大字节数，超出后保存摘要、hash 和预览。 |
| `AGENT_METRICS_CACHE_TTL_SECONDS` | `3600` | 管理端智能体统计 Redis 缓存过期时间。 |
| `ASSET_DERIVATIVES_ENABLED` | `false` | 是否启用素材派生格式生成预留开关。 |
| `ASSET_STORAGE_BACKEND` | `local` | `local` 或 `tencent_cos`。 |
| `COS_SECRET_ID` / `COS_SECRET_KEY` | `null` | 腾讯云 COS 凭证。 |
| `COS_REGION` / `COS_BUCKET` | `null` | 腾讯云 COS 地域和 bucket。 |
| `COS_PUBLIC_BASE_URL` | `null` | COS CDN 或公网访问 base URL。 |
| `COS_ASSET_PREFIX` | `article-assets` | COS 对象 key 前缀。 |
| `MAX_ASSET_BYTES` | `8388608` | 单个素材最大字节数。 |
| `MAX_ASSET_SLOTS_PER_ARTICLE` | `5` | 单篇文章默认最大自动配图槽位数。 |
| `ASSET_GENERATION_MAX_CONCURRENCY` | `3` | 单篇文章配图 slot 最大并发数。设置为 `1` 时退回串行执行。 |
| `ASSET_SLOT_FAILURE_POLICY` | `skip_and_continue` | 单个配图槽失败后的处理策略。当前支持失败槽跳过并继续其他槽。 |
| `GENERATED_ASSETS_DIR` | `generated-assets` | 后端保存下载图片和生成 SVG 的本地目录。相对路径按 API 进程工作目录解析。 |
| `GENERATED_ASSETS_URL_PATH` | `/generated-assets` | 生成素材的公开访问路径，FastAPI 会挂载为静态文件服务。 |
| `ASSET_DOWNLOAD_TIMEOUT_SECONDS` | `30` | Pexels 搜索和图片下载超时时间。 |
