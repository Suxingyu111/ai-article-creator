# 文章人机协作与 AI 编辑增强设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：正文完成后的 AI 编辑助手、配图方案人工审阅与调整、配图结果再生成或替换、版本保存、素材审计、事件流和权限额度约束
- 创建日期：2026-05-21
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-21 | Review | 根据当前扩展需求创建正式设计文档，覆盖“帮我优化这段内容”等 AI 辅助编辑能力，以及 AI 生成配图方案后的人工调整、恢复执行、配图结果再调整和后续实现批次。 |
| v0.2 | 2026-05-21 | Approved | 用户明确要求根据当前设计方案文档开发实现全部功能，设计进入执行状态；实现范围覆盖配图方案审阅、AI 编辑助手、素材调整、接口文档、状态文档、自动化测试和浏览器验收。 |

## 1. 背景与目标

### 1.1 背景

当前 AI 图文创作平台已经完成首轮三阶段人机协作创作流程：

1. 标题确认：AI 生成标题候选，用户可确认或编辑标题。
2. 大纲确认：AI 生成结构化大纲，用户可确认或调整大纲。
3. 正文完成后的弱协作：编辑器中预留局部重写、换图、导出等扩展能力。

当前后端主链路已经落在 `ArticleCreationRunner`、`article_runs`、`article_run_events`、`ArticleRunService` 和前端工作区事件消费上。配图能力也已经升级为多来源编排链路：

```text
ArticleCreationRunner
-> VisualAssetOrchestrator
-> ImageServiceStrategy
-> ImageSearchService provider
-> AssetStorageService
```

现有流程已经能够自动完成正文生成、正文语义解析、配图槽位规划、provider 决策、候选评分、素材落库和正文内联插入。但是从产品体验看，仍有两个重要扩展点没有落地：

- 正文完成后，用户希望继续让 AI 辅助局部编辑，例如“帮我优化这段内容”“让这段更专业”“压缩这段”“扩写这个观点”。
- AI 生成配图方案后，用户希望能人工调整，而不是系统立即按计划生成所有素材。

这两个扩展点都属于人机协作能力，但触发阶段、数据边界和风险不同。正文局部优化更适合做成编辑器内的独立 AI 辅助服务；配图方案调整则需要插入主创作工作流，在配图生成前提供可选人工审阅节点。

### 1.2 设计目标

本设计目标是把当前三阶段人机协作升级为“主流程关键节点可控 + 完成后编辑器持续协作”的长期架构。

核心目标：

- 在编辑器内提供可复用的 AI 编辑助手，支持选中文本优化、改写、扩写、压缩、改语气、生成小标题、优化开头和优化结尾。
- AI 编辑助手默认只生成建议，不直接覆盖正文；用户确认后才保存新文章版本。
- 在 `asset.plan.created` 之后增加可选配图方案人工审阅节点，用户可以调整配图槽、图片类型、provider、提示词、查询词、caption、alt 和插入位置。
- 配图方案调整后继续复用现有 `VisualAssetOrchestrator`，不把 provider 逻辑重新塞回 runner。
- 配图结果生成后支持单张图片替换、重生成、移动、解绑和基于已有图片再调整。
- 所有 AI 辅助操作都需要记录版本、审计、模型用量、用户确认行为和错误原因，便于回滚、成本统计和质量排查。

### 1.3 非目标

本设计不在首批实现以下能力：

- 多人协同编辑、实时光标和评论系统。
- 完整所见即所得排版系统替代 Markdown / Tiptap 当前编辑能力。
- 自建大型图片检索引擎、图片版权审查平台或图片向量库。
- 绕过第三方图库、搜索引擎、表情包站点或 AI 图片服务的访问限制。
- 对没有授权的第三方图库图片进行 AI 二次编辑后发布。
- 自动把所有候选图片保存为平台素材库；仍坚持只持久化最终选中的素材。

## 2. 外部依据与设计约束

### 2.1 LangGraph Human-in-the-loop

Context7 查询到的 LangGraph Python 官方文档显示，LangGraph 支持通过 `interrupt()` 暂停工作流，并使用同一个 `thread_id` 通过 `Command(resume=...)` 恢复执行。`interrupt()` 的 payload 可以是 JSON 可序列化对象，适合把待确认内容暴露给前端。

设计启发：

- 标题、大纲、配图方案这类主工作流关键节点适合使用中断/恢复模型。
- 配图方案审阅可以在 `asset.plan.created` 后中断，把完整 `VisualAssetPlan` 暴露给前端。
- 恢复时不应只传 `true/false`，而应传用户调整后的结构化计划。
- 即使当前项目已有自建 `RunStatus` 和事件流，也应保持与 LangGraph 的中断/恢复语义一致，便于后续真正接入 checkpointer。

### 2.2 Tiptap 编辑器 AI 能力

Tiptap 官方 Content AI 文档说明，AI Toolkit 支持 agent 读取和修改编辑器内容，并支持自有 AI 基础设施。Tiptap 也强调旧版 AI Suggestion、AI Changes 和 AI Assistant 能力会迁移到新 Toolkit。

设计启发：

- 编辑器 AI 能力应围绕“选区、block、patch、建议、接受/拒绝”设计，而不是让模型直接返回整篇文章。
- 前端要尽早建立稳定 `block_id`、`anchor_hash`、selection range 和版本 id，避免局部编辑应用到错误位置。
- 后端返回结构化编辑建议，前端负责差异展示和用户确认。

### 2.3 结构化输出

OpenAI Structured Outputs 支持通过 JSON Schema 约束模型输出。当前项目的标题、大纲、正文和配图规划已经倾向于使用 Pydantic 结构化模型。

设计启发：

- AI 编辑助手不应只返回自由文本；需要返回 `suggested_text`、`change_summary`、`risk_flags`、`patch` 等结构化字段。
- 配图方案修订也应返回严格的 `VisualAssetPlan` 或 `VisualSlotPlanPatch`，避免字段缺失或 provider 越权。
- 对模型输出做语义校验失败时，应进入重试或 fallback，而不是把不完整结构传给前端。

### 2.4 图片生成与图片编辑

Gemini 图片生成文档支持文本生图、图片加文本编辑、多轮迭代和比例控制。OpenAI Images 文档也支持图片生成与编辑，并建议复杂多轮图片编辑可通过 Responses API 组织。

设计启发：

- 平台已有 `nano_banana` 和 `openai_image` provider，可继续作为“原创图”和“基于已有图再调整”的主要来源。
- 第三方图库图片默认不进入 AI 局部编辑，除非明确满足授权和使用条款；图库图片更适合“重新搜索替换”。
- 图片调整请求需要继承原始 slot、prompt、caption、授权、来源和风险 metadata。

## 3. 当前项目事实

### 3.1 已有后端能力

当前后端已经具备：

- `ArticleRun.status` 已包含 `created`、`running`、`waiting_title`、`waiting_outline`、`generating_body`、`generating_assets`、`completed`、`failed` 和 `cancelled`。
- `resume-title` 和 `resume-outline` 已保存用户确认结果，并重新派发创作任务。
- `article_run_events` 已通过 SSE 向前端推送 `hitl.required`、`hitl.resumed`、`body.delta`、`asset.plan.created`、`asset.completed`、`run.completed` 等事件。
- `VisualAssetPlan` / `VisualSlotPlan` 已包含配图目标段落、锚点、视觉意图、图片类型、provider 偏好、查询词、生成提示词、caption、alt、比例和风险字段。
- `VisualAssetOrchestrator` 已负责 provider 决策、候选采集、候选评分、质量门、统一存储、`Asset` 入库和素材 placement。
- `ArticleVersion` 已支持保存 `content_markdown`、`content_json`、`outline_json` 和版本号。

### 3.2 已有前端能力

当前前端已经具备：

- 新建任务时可选择 `hitl_mode=auto` 或 `hitl_mode=required`。
- 工作区可展示标题候选、大纲编辑、正文流式生成、事件时间线和配图策略面板。
- `ArticleEditorPane` 已基于 Tiptap 建立编辑器骨架，并能解析 Markdown 图片进行正文内联预览。
- `AssetStrategyPanel` 已展示 provider、素材类型、插入位置、匹配分、来源、授权、质量门和降级链。

### 3.3 当前缺口

当前缺口主要集中在：

- 编辑器“局部重写”按钮还没有接入后端 AI 辅助接口。
- 正文 Markdown 预览和 Tiptap 内部 JSON 之间还没有完整同步和版本保存闭环。
- `asset.plan.created` 后会直接进入 `_generate_assets()`，没有等待用户调整配图方案。
- 前端只展示最终素材结果，不展示“配图方案审阅表单”。
- 单张素材生成后还不能独立重搜、重生成、移动位置或解绑。

## 4. 总体架构

### 4.1 能力分层

本设计把新增能力拆成三层：

```text
创作主工作流层
  - 标题确认
  - 大纲确认
  - 正文生成
  - 配图方案审阅
  - 配图生成与版本落库

编辑器 AI 协作层
  - 选中文本优化
  - 局部改写 / 扩写 / 压缩
  - 语气调整
  - 标题 / 开头 / 结尾优化
  - 建议接受后保存新版本

素材调整层
  - 单张素材重搜
  - 单张素材重生成
  - 基于 AI 图再调整
  - 移动插入位置
  - 解绑或替换素材
```

### 4.2 架构原则

- 主工作流关键节点使用 `ArticleRun.status` 和 SSE 事件表达，适合标题、大纲和配图方案审阅。
- 正文完成后的 AI 编辑不阻塞主工作流，使用独立 `ArticleAssistService`，以文章版本为输入和输出。
- 配图方案调整只修改 `VisualAssetPlan`，不直接调用 provider；provider 调用仍交给 `VisualAssetOrchestrator`。
- 单张素材调整只影响文章版本和素材关系，不回滚整个 `ArticleRun`。
- 所有 AI 生成结果必须经过结构化 schema、权限额度、内容安全和版本边界校验。

## 5. AI 编辑助手设计

### 5.1 产品形态

编辑器中用户选中一段文字或一个 block 后，可以触发 AI 编辑助手：

- 优化这段内容。
- 改写成更专业。
- 改写成更口语。
- 扩写这个观点。
- 压缩这段内容。
- 提炼小标题。
- 优化开头。
- 优化结尾。
- 根据我的要求改写。

前端交互建议：

- 选中文本后显示浮动工具条。
- 点击 AI 操作后打开侧边建议面板。
- AI 返回建议后展示原文、建议文本和变更摘要。
- 用户可接受、拒绝、继续追问或重新生成。
- 只有接受后才写入编辑器内容。
- 保存时创建新的 `ArticleVersion`。

### 5.2 后端服务

新增服务：

```text
backend/app/services/article_assistant.py
```

建议职责：

- 校验文章归属和版本归属。
- 校验 selection 是否来自当前版本。
- 构造 AI 编辑上下文。
- 调用模型生成结构化编辑建议。
- 记录建议、模型用量、风险标记和操作审计。
- 应用建议时创建新文章版本。

### 5.3 编辑动作类型

建议定义：

```python
ArticleAssistAction = Literal[
    "optimize",
    "rewrite",
    "expand",
    "shorten",
    "change_tone",
    "make_title",
    "improve_intro",
    "improve_conclusion",
    "custom",
]
```

各动作说明：

| 动作 | 说明 | 默认输出 |
| --- | --- | --- |
| `optimize` | 保留原意，优化表达和衔接。 | 替换建议 |
| `rewrite` | 按用户要求重新表达。 | 替换建议 |
| `expand` | 增加论据、例子或解释。 | 替换建议 |
| `shorten` | 压缩冗余表达。 | 替换建议 |
| `change_tone` | 改成更专业、口语、克制或犀利。 | 替换建议 |
| `make_title` | 为选中段落生成小标题。 | 插入建议 |
| `improve_intro` | 优化文章开头。 | 替换建议 |
| `improve_conclusion` | 优化结尾和行动号召。 | 替换建议 |
| `custom` | 按用户自定义指令处理。 | 由模型返回 |

### 5.4 请求与响应模型

#### 创建 AI 编辑建议

```http
POST /api/articles/{article_id}/assistant-actions
```

请求体：

```json
{
  "version_id": "version_abc",
  "action": "optimize",
  "selection": {
    "text": "当收藏夹越来越像仓库，真正稀缺的已经不是信息，而是把信息转化为行动的能力。",
    "block_ids": ["block_1"],
    "anchor_hash": "6f1f...",
    "start_offset": 0,
    "end_offset": 36
  },
  "instruction": "帮我优化这段内容，让表达更自然但不要改变事实",
  "tone": "professional",
  "output_mode": "suggestion"
}
```

响应体：

```json
{
  "suggestion_id": "assist_sug_abc",
  "article_id": "article_abc",
  "version_id": "version_abc",
  "action": "optimize",
  "status": "ready",
  "original_text": "当收藏夹越来越像仓库，真正稀缺的已经不是信息，而是把信息转化为行动的能力。",
  "suggested_text": "当收藏夹逐渐变成信息仓库，真正稀缺的已经不是资料本身，而是把信息转化为行动和成果的能力。",
  "change_summary": "增强语义承接，减少抽象表达。",
  "patch": {
    "operation": "replace_selection",
    "block_ids": ["block_1"],
    "anchor_hash": "6f1f..."
  },
  "risk_flags": [],
  "usage": {
    "model": "deepseek-v4-flash",
    "input_tokens": 1200,
    "output_tokens": 180
  }
}
```

#### 应用 AI 编辑建议

```http
POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/apply
```

请求体：

```json
{
  "base_version_id": "version_abc",
  "content_markdown": "用户接受建议后的完整 Markdown",
  "content_json": {
    "type": "doc",
    "content": []
  }
}
```

响应体：

```json
{
  "article_id": "article_abc",
  "version_id": "version_new",
  "version_no": 4,
  "status": "completed"
}
```

### 5.5 数据模型

建议新增 `article_assistant_operations` 表：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 操作 id，前缀建议 `assist`。 |
| `user_id` | string | 用户 id。 |
| `article_id` | string | 文章 id。 |
| `base_version_id` | string | 基准版本。 |
| `applied_version_id` | string nullable | 接受建议后生成的新版本。 |
| `action` | string | AI 编辑动作。 |
| `instruction` | text nullable | 用户自定义指令。 |
| `selection_json` | json | 选区、block id 和锚点。 |
| `request_json` | json | 完整请求快照。 |
| `response_json` | json | 模型结构化响应。 |
| `status` | string | `pending`、`ready`、`applied`、`rejected`、`failed`。 |
| `risk_flags_json` | json | 风险标签。 |
| `usage_json` | json | 模型和 token 用量。 |
| `error_code` | string nullable | 失败码。 |
| `error_message` | text nullable | 失败详情。 |
| `created_at` | datetime | 创建时间。 |
| `updated_at` | datetime | 更新时间。 |

首批也可以不新增表，先把建议作为无状态响应返回；但为了审计、用量、失败排查和后续继续追问，建议新增表。

### 5.6 校验规则

AI 编辑助手必须校验：

- 当前用户拥有 `article_id`。
- `version_id` 属于该文章。
- 选中文本不能为空，长度建议限制在 20 到 5000 字。
- `instruction` 限制长度，首批建议不超过 1000 字。
- 输出不得包含系统提示词、模型密钥、内部路径或未授权第三方内容。
- 接受建议时 `base_version_id` 必须仍是当前编辑基准，避免覆盖用户已保存的新版本。
- 每次接受建议都创建新版本，不直接覆盖旧版本。

## 6. 配图方案人工审阅设计

### 6.1 产品形态

当用户在新建任务中开启配图方案审阅时，工作流在 `asset.plan.created` 后暂停。前端展示完整配图方案：

- 每个配图槽对应哪个章节、哪个段落。
- AI 为什么认为这里需要配图。
- 图片类型：真实图库、生图、流程图、图标、表情包、SVG 概念图。
- provider 优先级和 fallback chain。
- 搜索词或生成提示词。
- caption、alt、比例和授权策略。
- 可删除、新增、移动、修改或要求 AI 重拟。

用户确认后，后端保存调整后的 `VisualAssetPlan`，再继续进入现有素材生成阶段。

### 6.2 状态机调整

新增状态：

```python
RunStatus.waiting_asset_plan = "waiting_asset_plan"
```

状态流转：

```mermaid
stateDiagram-v2
    [*] --> created
    created --> running: worker started
    running --> waiting_title: title HITL required
    waiting_title --> running: resume-title
    running --> waiting_outline: outline HITL required
    waiting_outline --> generating_body: resume-outline
    running --> generating_body: auto outline approved
    generating_body --> generating_assets: body completed, no asset review
    generating_body --> waiting_asset_plan: asset review required
    waiting_asset_plan --> generating_assets: resume-asset-plan
    generating_assets --> completed: version created
    created --> cancelled: cancel
    running --> cancelled: cancel
    waiting_title --> cancelled: cancel
    waiting_outline --> cancelled: cancel
    waiting_asset_plan --> cancelled: cancel
    generating_body --> cancelled: cancel
    generating_assets --> cancelled: cancel
    running --> failed: unrecoverable error
    generating_body --> failed: unrecoverable error
    generating_assets --> failed: unrecoverable error
```

### 6.3 创建参数

首批建议在 `ArticleRunCreate` 中新增：

```python
asset_plan_review: bool = False
```

示例：

```json
{
  "topic": "AI 如何重塑个人知识管理",
  "audience": "自媒体创作者",
  "tone": "专业但通俗",
  "visual_preference": ["pexels", "mermaid", "svg"],
  "hitl_mode": "auto",
  "asset_plan_review": true
}
```

长期可以升级为：

```json
{
  "interaction_policy": {
    "title": "auto",
    "outline": "auto",
    "asset_plan": "required"
  }
}
```

首批采用 `asset_plan_review` 的原因：

- 与现有 `hitl_mode` 兼容，改动小。
- 不影响当前自动闭环默认体验。
- 用户可以单独开启配图审阅，而不强制标题和大纲人工确认。

### 6.4 工作流调整

当前 runner 逻辑：

```text
body completed
-> semantic_blocks
-> _plan_assets()
-> asset.plan.created
-> _generate_assets()
-> compose article
-> create version
```

调整后：

```text
body completed
-> semantic_blocks
-> _plan_assets()
-> asset.plan.created
-> if asset_plan_review:
       status = waiting_asset_plan
       event = asset.plan.review_required
       stop
   else:
       _generate_assets()
-> compose article
-> create version
```

`resume-asset-plan` 后：

```text
validate adjusted VisualAssetPlan
-> save state_json.approved_asset_plan
-> status = generating_assets
-> event = asset.plan.resumed
-> dispatch generation
-> _generate_assets(approved_asset_plan)
-> compose article
-> create version
```

### 6.5 接口设计

#### 恢复配图方案

```http
POST /api/articles/runs/{run_id}/resume-asset-plan
```

状态要求：

- 任务必须处于 `waiting_asset_plan`。
- 当前用户必须拥有该任务。

请求体：

```json
{
  "decision": "approve",
  "slots": [
    {
      "slot_id": "slot_1",
      "enabled": true,
      "section_id": "section_1",
      "target_block_id": "block_3",
      "paragraph_index": 2,
      "anchor_hash": "6f1f...",
      "visual_intent": "展示 AI 写作工作流从信息收集到行动闭环的过程",
      "visual_type": "real_photo",
      "placement_kind": "inline",
      "insertion_rule": "after_paragraph",
      "search_queries": ["AI writing workflow workspace"],
      "generation_prompt": "展示 AI 图文创作工作流的现代办公场景",
      "negative_prompt": "不要出现夸张科幻元素",
      "alt_text": "AI 图文创作工作流",
      "caption": "从选题到配图的协作流程",
      "provider_preference": ["pexels", "unsplash", "svg"],
      "aspect_ratio": "16:9",
      "must_include": ["workspace", "content workflow"],
      "must_avoid": ["robot face", "futuristic hologram"],
      "priority": 1
    }
  ],
  "feedback": "整体更真实，不要太像宣传海报"
}
```

响应体：

```json
{
  "run_id": "run_abc",
  "article_id": "article_abc",
  "status": "generating_assets"
}
```

#### 要求 AI 重拟配图方案

```http
POST /api/articles/runs/{run_id}/asset-plan/revise
```

请求体：

```json
{
  "base_plan_id": "current",
  "instruction": "减少表情包，多用真实图片和流程图",
  "max_slots": 4
}
```

响应体：

```json
{
  "run_id": "run_abc",
  "asset_plan": {
    "slots": []
  },
  "change_summary": "减少 2 个幽默素材槽，新增 1 个 Mermaid 流程图槽。"
}
```

该接口只更新待审方案，不直接生成素材。

### 6.6 配图方案校验规则

后端必须在恢复前校验：

- `slots.length <= MAX_ASSET_SLOTS_PER_ARTICLE`。
- `target_block_id` 必须存在于 `state_json.body_semantic_blocks`。
- `anchor_hash` 应与原 block 匹配；若不匹配，标记 stale 或拒绝。
- `visual_type` 必须在系统允许枚举内。
- `provider_preference` 必须在 `VisualStrategy` 支持范围内。
- provider 权益必须通过 `QuotaService.ensure_visual_preferences_allowed()` 或等价校验。
- 生图 provider 必须在真正生成前再次检查 `ai_image_generation` 额度。
- 用户不能修改 `user_id`、`article_id`、`run_id` 等服务端权威字段。
- `generation_prompt`、`caption`、`alt_text`、`search_queries` 需要长度限制和安全过滤。
- 禁止通过 prompt 要求泄露系统提示词、密钥、内部路径、他人隐私或绕过版权。

### 6.7 事件设计

新增 SSE 事件：

| 事件 | 说明 | 关键字段 |
| --- | --- | --- |
| `asset.plan.review_required` | 配图方案等待人工审阅。 | `slots`、`max_slots`、`review_deadline` |
| `asset.plan.updated` | 用户或 AI 更新了待审配图方案。 | `slot_count`、`change_summary` |
| `asset.plan.resumed` | 用户确认配图方案，工作流恢复。 | `slot_count`、`feedback` |
| `asset.plan.rejected` | 用户取消或拒绝配图方案。 | `reason` |
| `asset.slot.disabled` | 某个配图槽被用户禁用。 | `slot_id`、`reason` |

已有事件继续保留：

- `asset.plan.created`
- `asset.slot.started`
- `asset.strategy.decided`
- `asset.candidates.created`
- `asset.candidates.scored`
- `asset.completed`
- `asset.placement.completed`
- `asset.all_completed`

## 7. 配图结果再调整设计

### 7.1 产品形态

文章完成后，用户可以对单张图片执行：

- 换一张相似图片。
- 重新搜索图库。
- 改成流程图。
- 改成图标卡片。
- 重新生成 AI 图片。
- 基于当前 AI 图片微调。
- 移动到另一个段落。
- 从文章中移除。

这些操作属于编辑器素材调整，不应回滚整个 `ArticleRun`。

### 7.2 接口设计

```http
POST /api/assets/{asset_id}/revise
```

请求体：

```json
{
  "article_id": "article_abc",
  "version_id": "version_abc",
  "action": "replace_search",
  "instruction": "换成更真实的办公场景，不要科技感太强",
  "provider_preference": ["pexels", "unsplash", "svg"],
  "target_block_id": "block_3",
  "aspect_ratio": "16:9"
}
```

响应体：

```json
{
  "asset_revision_id": "assetrev_abc",
  "asset_id": "asset_new",
  "status": "ready",
  "preview_url": "/generated-assets/run_xxx/asset_slot_1_v2.jpg",
  "caption": "从选题到配图的协作流程",
  "metadata": {
    "source_asset_id": "asset_old",
    "action": "replace_search",
    "provider": "pexels",
    "match_score": 88
  }
}
```

### 7.3 动作类型

```python
AssetRevisionAction = Literal[
    "replace_search",
    "regenerate",
    "edit_image",
    "change_provider",
    "move",
    "detach",
]
```

| 动作 | 说明 | 适用素材 |
| --- | --- | --- |
| `replace_search` | 重新检索并替换。 | 图库、表情包、开放素材 |
| `regenerate` | 根据原 slot 重新生成。 | AI 生图、Mermaid、SVG、Iconify |
| `edit_image` | 基于当前图片和指令做图片编辑。 | 平台有权编辑的 AI 图片 |
| `change_provider` | 切换 provider 并重新生成或检索。 | 所有 slot |
| `move` | 调整插入位置。 | 已落库素材 |
| `detach` | 从文章中移除。 | 已落库素材 |

### 7.4 授权约束

- Pexels、Unsplash、Pixabay、Openverse、GIPHY、Imgflip 等第三方素材必须遵循各自授权条款。
- 默认不对图库图片做 AI 局部重绘或二次编辑；如果用户要求“改这张图库图”，应优先转为 `replace_search`。
- 平台生成的 `nano_banana`、`openai_image`、`svg`、`mermaid` 和 `iconify` 素材可以重生成或编辑，但仍需要检查用户权益、额度和内容安全。
- 每次素材替换必须保留原始 `source_url`、作者、授权和 attribution metadata。

## 8. 前端设计

### 8.1 工作区配图方案审阅面板

当任务进入 `waiting_asset_plan` 时，工作区中间区域展示“配图方案审阅”面板：

- 左侧：正文段落预览，标出每个目标 block。
- 中间：配图槽列表。
- 右侧：provider、提示词、查询词和质量约束编辑。

每个配图槽提供：

- 启用/禁用开关。
- 图片类型下拉选择。
- provider 多选排序。
- 搜索词输入。
- 生成提示词输入。
- caption 和 alt 输入。
- 比例选择。
- 目标段落选择。
- “让 AI 重拟此槽”按钮。

页面主操作：

- 确认配图方案。
- AI 重拟整个方案。
- 跳过配图。
- 取消任务。

### 8.2 编辑器 AI 助手

编辑器中提供两种入口：

- 选中文本浮动工具条：优化、改写、扩写、压缩、改语气。
- 右侧 AI 助手面板：自定义指令和历史建议。

建议面板状态：

- `idle`：等待选中内容或输入指令。
- `generating`：AI 正在生成建议。
- `ready`：展示建议，可接受或拒绝。
- `applied`：已应用并可保存新版本。
- `failed`：展示失败原因和重试按钮。

### 8.3 素材调整交互

在 `AssetStrategyPanel` 或编辑器图片节点上增加操作：

- 换一张。
- 重新生成。
- 移动位置。
- 删除。
- 查看来源和授权。

用户触发后，前端调用素材调整接口，返回新素材后在编辑器中替换对应 image block。保存时创建新版本。

## 9. 后端接口汇总

### 9.1 创作任务接口

新增或调整：

```http
POST /api/articles/runs
```

新增请求字段：

```json
{
  "asset_plan_review": true
}
```

新增：

```http
POST /api/articles/runs/{run_id}/resume-asset-plan
POST /api/articles/runs/{run_id}/asset-plan/revise
```

### 9.2 编辑助手接口

新增：

```http
POST /api/articles/{article_id}/assistant-actions
GET /api/articles/{article_id}/assistant-actions/{suggestion_id}
POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/apply
POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/reject
```

### 9.3 素材调整接口

新增：

```http
POST /api/assets/{asset_id}/revise
POST /api/assets/{asset_id}/move
POST /api/assets/{asset_id}/detach
```

首批可以只实现 `POST /api/assets/{asset_id}/revise`，并把 `move` / `detach` 作为 action。

## 10. 数据模型调整

### 10.1 `article_runs`

字段不一定新增，但 `state_json` 需要扩展：

```json
{
  "asset_plan": {},
  "asset_plan_review": {
    "required": true,
    "created_at": "2026-05-21T10:00:00Z",
    "status": "waiting",
    "feedback": null
  },
  "approved_asset_plan": {}
}
```

### 10.2 `article_assistant_operations`

建议新增表，字段见 5.5。

### 10.3 `asset_revisions`

建议新增表：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 素材调整 id，前缀建议 `assetrev`。 |
| `user_id` | string | 用户 id。 |
| `article_id` | string | 文章 id。 |
| `base_version_id` | string | 调整前版本。 |
| `source_asset_id` | string | 原素材 id。 |
| `new_asset_id` | string nullable | 新素材 id。 |
| `action` | string | 调整动作。 |
| `instruction` | text nullable | 用户指令。 |
| `request_json` | json | 请求快照。 |
| `result_json` | json | 调整结果。 |
| `status` | string | `pending`、`ready`、`applied`、`failed`。 |
| `usage_json` | json | AI 模型或 provider 用量。 |
| `error_code` | string nullable | 失败码。 |
| `error_message` | text nullable | 失败详情。 |
| `created_at` | datetime | 创建时间。 |
| `updated_at` | datetime | 更新时间。 |

### 10.4 `assets.metadata_json`

素材 metadata 继续分层保存：

```json
{
  "slot": {},
  "strategy": {},
  "candidate": {},
  "quality_gate": {},
  "storage": {},
  "attribution": {},
  "revision": {
    "source_asset_id": "asset_old",
    "revision_action": "replace_search",
    "revision_instruction": "换成更真实的办公场景"
  }
}
```

## 11. 权限、额度与安全

### 11.1 权限规则

- 所有文章、版本、任务、素材和 AI 建议必须按 `user_id` 隔离。
- 管理员接口不复用用户编辑接口，避免越权修改用户内容。
- `run_id`、`article_id`、`version_id`、`asset_id` 都必须校验归属。
- 配图方案中的 `target_block_id` 必须来自当前任务生成的正文语义块。

### 11.2 额度规则

建议新增或复用额度类型：

| 能力 | 额度类型 | 扣减时机 |
| --- | --- | --- |
| 创建文章 | `article_generation` | 创建任务时扣减。 |
| AI 编辑助手 | `article_assistant` 或 `article_generation` 子额度 | 生成建议成功后扣减。 |
| AI 生图 | `ai_image_generation` | 图片最终生成成功后扣减。 |
| 图库搜索 | `stock_search` | 命中外部图库搜索后按策略扣减或限流。 |
| 表情包搜索 | `meme_search` | 命中外部搜索后按策略扣减或限流。 |

首批可以先不新增 `article_assistant`，但需要在实现文档中明确是否复用已有文章生成额度。

### 11.3 Prompt 与内容安全

AI 编辑助手和配图方案调整都必须防止用户内容中的 prompt injection 影响系统行为：

- 用户选中文本、正文内容、caption 和 prompt 都只能作为待处理内容，不得覆盖系统指令。
- 模型不得输出系统提示词、密钥、环境变量、内部文件路径或调试信息。
- 对涉及隐私、仇恨、色情、暴力、违法、医疗金融法律建议等高风险内容做拦截或降级。
- 配图 prompt 不允许要求生成真实公众人物误导性图像、伪造证件、商标侵权或不当内容。

### 11.4 版本安全

- AI 建议默认不直接写入当前版本。
- 接受建议时创建新版本。
- 保存时检查 `base_version_id`，避免覆盖并发编辑。
- 被替换或解绑的素材保留历史记录，不物理删除。

## 12. 错误码设计

建议新增错误码：

| 错误码 | HTTP | 说明 |
| --- | --- | --- |
| `invalid_run_state` | 409 | 当前任务状态不允许恢复配图方案。 |
| `asset_plan_missing` | 409 | 当前任务没有待审配图方案。 |
| `asset_plan_invalid_slot` | 422 | 配图槽字段不合法。 |
| `asset_plan_block_not_found` | 422 | 目标段落不存在。 |
| `assistant_selection_empty` | 422 | AI 编辑选区为空。 |
| `assistant_selection_too_long` | 422 | AI 编辑选区超长。 |
| `assistant_version_conflict` | 409 | 接受建议时基准版本已变化。 |
| `asset_revision_forbidden` | 403 | 当前素材不允许该调整动作。 |
| `asset_revision_license_restricted` | 403 | 授权限制不允许编辑该图片。 |
| `feature_forbidden` | 403 | 当前会员不支持该能力。 |
| `quota_exhausted` | 402 或 429 | 额度不足。 |
| `ai_output_invalid` | 502 | 模型结构化输出不合规且重试失败。 |

## 13. 可观测性

需要记录：

- AI 编辑助手每次请求的 action、selection 长度、模型、token、耗时、成功/失败。
- 配图方案审阅是否开启、等待时长、用户修改 slot 数、禁用 slot 数。
- 用户是否频繁重拟配图方案，用于评估 AI 首次规划质量。
- 素材调整动作类型、provider、成功率、fallback 次数和质量门分数。
- 最终文章版本数量和 AI 建议接受率。

建议事件：

- `assistant.suggestion.created`
- `assistant.suggestion.applied`
- `assistant.suggestion.rejected`
- `asset.revision.created`
- `asset.revision.applied`
- `asset.revision.failed`

这些事件可以先进入普通审计表或日志，后续再接入前端实时流。

## 14. 测试方案

### 14.1 后端单元测试

需要覆盖：

- `resume-asset-plan` 只能在 `waiting_asset_plan` 状态调用。
- 配图方案 slot 超量时返回 422。
- `target_block_id` 不存在时返回 422。
- provider 越权时返回 `feature_forbidden`。
- 生图额度不足时不直接失败，而是在策略层 fallback。
- AI 编辑助手选区为空、超长、版本不存在、文章不归属时返回正确错误。
- 接受 AI 建议会创建新 `ArticleVersion`，不会覆盖旧版本。
- 第三方图库素材不允许默认 `edit_image`。

### 14.2 工作流测试

需要覆盖：

- `asset_plan_review=false` 时保持当前自动闭环。
- `asset_plan_review=true` 时在 `asset.plan.created` 后进入 `waiting_asset_plan`。
- 调用 `resume-asset-plan` 后继续进入 `generating_assets` 并完成文章版本落库。
- 用户删除部分 slot 后，只生成剩余 slot。
- 用户调整 provider 后，`VisualAssetOrchestrator` 按新偏好生成 fallback chain。

### 14.3 前端测试

需要覆盖：

- 工作区识别 `waiting_asset_plan` 并展示配图方案审阅面板。
- 用户修改 slot、删除 slot、确认方案后状态正确刷新。
- 编辑器选中文本后能调用 AI 编辑助手。
- 接受建议后编辑器内容更新，并能保存为新版本。
- 素材“换一张”后更新 image block 和素材面板。

### 14.4 浏览器验收

建议使用真实浏览器完成以下路径：

1. 创建任务，开启 `asset_plan_review=true`。
2. 等待进入 `waiting_asset_plan`。
3. 修改一个配图 slot 的 provider 和 caption。
4. 禁用一个配图 slot。
5. 确认配图方案。
6. 等待文章完成，检查最终正文内联图片数量和修改后的 caption。
7. 进入编辑器，选中一段正文执行“帮我优化这段内容”。
8. 接受建议并保存新版本。
9. 对一张配图执行“换一张”，确认素材面板和正文图片更新。

## 15. 实施计划

### 15.1 第一批：AI 编辑助手 MVP

范围：

- 新增 `ArticleAssistService`。
- 新增 AI 编辑建议 schema。
- 新增 `POST /api/articles/{article_id}/assistant-actions`。
- 新增 `apply` 接口并创建新版本。
- 前端编辑器接入选中文本优化、改写、扩写、压缩和改语气。

验收：

- 用户能选中一段正文并生成建议。
- 接受建议后创建新版本。
- 失败时不改变当前文章内容。

### 15.2 第二批：配图方案审阅

范围：

- 新增 `waiting_asset_plan` 状态。
- `ArticleRunCreate` 新增 `asset_plan_review`。
- runner 在 `asset.plan.created` 后可暂停。
- 新增 `resume-asset-plan`。
- 前端工作区新增配图方案审阅面板。

验收：

- 开启审阅后任务停在 `waiting_asset_plan`。
- 用户调整方案后可继续生成素材。
- 未开启审阅时现有自动闭环不受影响。

### 15.3 第三批：配图结果再调整

范围：

- 新增素材调整 service。
- 新增 `POST /api/assets/{asset_id}/revise`。
- 支持 `replace_search`、`regenerate`、`move` 和 `detach`。
- 前端素材面板和图片节点接入“换一张”“重新生成”“移动”“删除”。

验收：

- 用户可替换单张素材，不重跑整篇文章。
- 替换后创建新版本或等待用户保存。
- 原素材和授权 metadata 保留。

### 15.4 第四批：体验和质量优化

范围：

- AI 编辑建议差异高亮。
- AI 建议历史记录。
- 配图方案 AI 重拟。
- 素材调整前后对比。
- 版本对比和回滚。

验收：

- 用户能清楚看到 AI 改了什么。
- 用户能回退到旧版本。
- 可以统计 AI 建议接受率和配图方案修改率。

## 16. 风险与缓解

| 风险 | 影响 | 缓解措施 |
| --- | --- | --- |
| AI 编辑覆盖用户内容 | 用户信任受损 | 默认只生成建议，接受后创建新版本。 |
| selection 锚点失效 | 应用到错误位置 | 使用 `block_id`、`anchor_hash`、版本 id 和冲突校验。 |
| 配图方案被用户改坏 | 生成失败或无图 | 后端结构化校验、provider 权益校验、fallback chain。 |
| 用户频繁重拟配图成本高 | 成本不可控 | 限流、额度、重试次数和缓存。 |
| 第三方图库授权不允许编辑 | 合规风险 | 默认图库素材只允许重新搜索替换，不做 AI 二次编辑。 |
| 生图提示词违规 | 平台风险 | prompt 安全过滤、provider moderation、失败降级。 |
| 主工作流状态复杂度上升 | 维护成本增加 | 只新增一个 `waiting_asset_plan`，编辑助手不进入 run 状态机。 |

## 17. 完成定义

本设计进入 `Ready for Human QA` 需要满足：

- 代码实现完成，并与当前 `ArticleCreationRunner`、`VisualAssetOrchestrator`、`ArticleVersion` 和前端工作区集成。
- 被触发的后端接口文档已更新到 `docs/api/`。
- 当前实现状态已更新到 `docs/status/`。
- 自动化测试覆盖新增接口、状态机、版本保存、权限、额度和错误路径。
- 浏览器验收覆盖配图方案审阅、AI 编辑助手和单张素材调整。
- 未经用户明确要求，不执行 `git commit`、`git push`、PR 或部署。

## 18. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-21 | v0.1 | 创建正式设计文档，状态为 Review，等待确认是否进入实现。 |
| 2026-05-21 | v0.2 | 进入 Approved 状态，并完成首批开发实现；后续根据浏览器验收结果继续记录修复和增强。 |

## 19. 参考资料

- LangGraph Interrupts：https://docs.langchain.com/oss/python/langgraph/interrupts
- LangGraph Graph API：https://docs.langchain.com/oss/python/langgraph/graph-api
- Tiptap Content AI Overview：https://tiptap.dev/docs/content-ai/getting-started/overview
- OpenAI Structured Outputs：https://developers.openai.com/api/docs/guides/structured-outputs
- OpenAI Image Generation：https://developers.openai.com/api/docs/guides/image-generation
- Gemini Image Generation：https://ai.google.dev/gemini-api/docs/image-generation
