# AI 核心创作流程实现状态

更新时间：2026-05-20

## 已完成范围

- 根据 `docs/design/ai-core-creation-workflow-design.md` 完成首批 AI 核心创作流程实现。
- 新增 DeepSeek/OpenAI 兼容 AIClient：
  - 支持 `AsyncOpenAI`。
  - 支持 `base_url`、`api_key`、timeout 和 transport retry 配置。
  - 未配置 `DEEPSEEK_API_KEY` 时自动使用本地确定性生成器，方便本地开发和浏览器验证。
- 实现 5 个智能体串行 runner：
  - 标题生成 Agent。
  - 大纲生成 Agent。
  - 正文创作 Agent。
  - 配图分析 Agent。
  - 配图生成 Agent。
- 实现默认自动创作闭环与可选 Human-in-the-loop 创作状态机：
  - `hitl_mode=auto` 为默认值，创建任务后 worker 会自动选择标题、自动确认大纲，并串行完成正文、配图和文章版本落库。
  - `hitl_mode=required` 会保留人工确认流程，标题阶段进入 `waiting_title`，大纲阶段进入 `waiting_outline`。
  - 用户确认标题或大纲后重新入队，继续执行后续 Agent。
- 实现正文流式事件：
  - `body.section.started`
  - `body.delta`
  - `body.section.completed`
  - `body.completed`
- 实现文章版本落库：
  - 生成完成后创建 `ArticleVersion`。
  - 更新 `Article.title`、`Article.status`、`Article.current_version_id`。
  - 更新 `ArticleRun.status` 和完成时间。
- 实现素材占位落库：
  - 生成 `Asset` 记录。
  - 最终 Markdown 中追加图片引用。
  - 当前未配置真实对象存储时使用本地占位 URL。
  - 配图槽位会写入 `asset.candidates.created`、`asset.completed` 和 `asset.all_completed` 事件。
- 实现 arq worker 任务：
  - 新增 `generate_article_run`。
  - 更新 `WorkerSettings.functions`。
  - `ARTICLE_GENERATION_DISPATCH_MODE=arq` 时创建任务后自动入队。
- 实现本地后台执行模式：
  - `ARTICLE_GENERATION_DISPATCH_MODE=local` 时，创建任务或 HITL 确认后由 FastAPI `BackgroundTasks` 在响应返回后继续执行。
  - 本地开发不再依赖手动启动 arq worker，避免确认标题或大纲后停在 `run.queued`。
- 增强 SSE：
  - 默认保持历史事件回放。
  - `follow=true` 时持续读取新增事件，直到任务进入终态。
  - SSE `id` 使用事件 `sequence`，支持 `Last-Event-ID` 续传。
- 新增文章管理后端接口：
  - `GET /api/articles`
  - `GET /api/articles/{article_id}`
  - `GET /api/articles/{article_id}/versions`
  - `GET /api/articles/{article_id}/assets`
  - `PATCH /api/articles/{article_id}`
  - `POST /api/articles/{article_id}/archive`
- 前端完成真实数据接入：
  - 文章库页面接入 `GET /api/articles`。
  - 工作台订阅 `events?follow=true`。
  - 工作台展示 5 个 Agent 状态、标题候选、大纲、正文流式内容和素材事件。
  - 工作台不再展示固定样例标题/大纲；只有收到真实 `title.candidates.created` 或 `outline.created` 事件后才展示对应确认表单内容。
  - “确认标题”“确认大纲”按钮会根据真实任务状态启用，非法状态下不会发送请求。
  - 工作台在 `run.completed`、`run.failed`、`run.cancelled` 后主动关闭 `EventSource`，避免终态任务重复重连。
  - 文章库显示每篇文章的素材数量，并在顶部汇总当前页已落库素材。
  - 编辑器页面读取文章详情、当前版本 Markdown 和文章素材列表。

## 涉及模块

### 后端

- `backend/app/ai/client.py`
- `backend/app/ai/schemas.py`
- `backend/app/workflows/article_creation/runner.py`
- `backend/app/workers/article_generation.py`
- `backend/app/workers/arq_worker.py`
- `backend/app/services/run_events.py`
- `backend/app/services/article_runs.py`
- `backend/app/services/articles.py`
- `backend/app/api/routes/article_runs.py`
- `backend/app/api/routes/articles.py`
- `backend/app/schemas/articles.py`
- `backend/app/core/config.py`

### 前端

- `frontend/src/api/articles.ts`
- `frontend/src/types/articles.ts`
- `frontend/src/api/articleRuns.ts`
- `frontend/src/stores/articleRuns.ts`
- `frontend/src/views/ArticleLibraryView.vue`
- `frontend/src/views/WorkspaceView.vue`
- `frontend/src/views/EditorView.vue`
- `frontend/src/components/AgentTimeline.vue`
- `frontend/src/components/ArticleEditorPane.vue`
- `frontend/src/components/AssetStrategyPanel.vue`
- `frontend/src/components/StatusPill.vue`
- `frontend/src/main.ts`

## 业务约束

- 当前所有文章管理接口都按当前登录用户隔离。
- 写接口继续要求 CSRF。
- 创建任务仍会扣减 `article_generation` 配额。
- 配图生成当前实现为可验证的本地占位链路，后续可替换为 Pexels、对象存储或 AI 生图 provider。
- 未配置 `DEEPSEEK_API_KEY` 时不会调用外部大模型，便于本地开发；配置后 `AIClient` 会使用 OpenAI SDK 调用 DeepSeek OpenAI 兼容接口。
- 默认 `ARTICLE_GENERATION_DISPATCH_MODE=disabled`，避免测试环境误连 Redis；本地联调推荐设置为 `local`，部署时可设置为 `arq` 并启动独立 worker。

## 已执行验证

- 新增后端测试：
  - `backend/tests/test_article_generation_workflow.py`
  - `backend/tests/test_articles_api.py`
- 新增前端测试：
  - `frontend/src/api/articles.test.ts`
- 已执行：
  - `backend/.venv/bin/ruff check backend/app backend/tests`
  - `backend/.venv/bin/python -m pytest`
  - `npm run test:unit`
  - `npm run build`
- 浏览器验证：
  - 使用本地后端、arq worker、Redis DB 4 和前端开发服务器完成注册、创建选题、异步生成、SSE 实时事件、文章库列表、从文章库进入编辑器的完整链路。
  - 验证生成任务完成后出现 5 个 Agent 全部完成、64 条事件、正文 567 字符、文章库总数 1、编辑器可读取当前版本 Markdown。
  - 验证完成态 SSE 不再循环重连，文章库表格无桌面横向溢出，浏览器错误日志为空。
- 2026-05-19 补充修复：
  - 修复本地开发时 `localhost` 与 `127.0.0.1` 混用导致 session cookie 不随创建任务请求发送的问题。
  - 本地开发模式下前端 API 请求改为同源 `/api`，由 Vite proxy 转发到 `VITE_API_BASE_URL` 指定的后端，避免 CORS 与 cookie 归属不一致。
  - 缩短 `quota_transactions`、`agent_execution_logs`、邮箱验证 token、密码重置 token 的 ID 前缀，避免 MySQL `String(40)` 主键列插入时报 `Data too long for column 'id'`。
  - 修复真实 DeepSeek 调用时标题、大纲、配图分析智能体可能返回非目标 schema JSON 导致任务失败的问题，结构化智能体现在会使用 JSON Schema 提示、按 `AI_SEMANTIC_MAX_RETRIES` 做语义修复重试，最终仍不合规时使用本地 fallback 保持任务可终止。
  - 修复 `openai==2.37.0` 流式事件对象使用 `delta` 字段时正文流式读取报 `ContentDeltaEvent object has no attribute content` 的兼容问题，同时保留官方示例中的 `content` 字段读取。
  - 修复创作流程没有真正停在标题/大纲确认点的问题，`resume-title` 和 `resume-outline` 现在会保存用户确认内容、写入 HITL 事件并重新派发 arq 任务。
  - 修复各阶段重复使用同一个 arq job id 导致确认标题/大纲后任务被 arq 去重、不继续执行的问题；现在每次派发都会生成包含状态和随机后缀的唯一 job id。
  - 修复工作台确认按钮在后端状态不匹配时“看似无反应”的问题，前端现在显示真实错误，并在状态满足时才允许确认。
  - 为 OpenAI SDK 流式读取补充空闲超时处理，真实模型长时间不返回新 token 时不会让 worker 永久卡住；浏览器验收时 worker 使用 `AI_STREAM_READ_TIMEOUT_SECONDS=30` 验证超时收束能力。
  - 浏览器端到端验证重新跑通：创建任务、AI 标题候选、确认标题、AI 大纲、确认大纲、正文流式输出、文章完成和进入编辑器按钮出现；截图保存在 `output/playwright/hitl-flow/`。
  - 修复本地未启动 arq worker 时确认标题后只写入 `run.queued`、但无人消费导致大纲长期不生成的问题；本地 `.env` 已切换为 `ARTICLE_GENERATION_DISPATCH_MODE=local`，确认标题后由 API 后台任务继续生成大纲。
  - 修复浏览器刷新或离开页面时旧 SSE 长连接取消导致服务端 asyncmy 连接终止偶发报错的问题；SSE 登录态校验、历史回放和 `follow=true` 轮询都改为短会话读取，不再持有 FastAPI 请求级数据库 session，客户端断开时安静退出。
- 2026-05-20 补充实现：
  - 将首版默认创作策略从“必须人工确认标题/大纲”调整为 `hitl_mode=auto` 自动闭环，满足输入选题后直接生成完整文章的验收目标。
  - 保留 `hitl_mode=required`，用户需要标题和大纲确认时仍可使用 `resume-title` 与 `resume-outline`。
  - 新增 `hitl.required` 事件，并保留 `hitl.waiting` 兼容旧前端事件消费。
  - 新增 `GET /api/articles/{article_id}/assets`，编辑器可读取真实素材记录；`GET /api/articles` 列表项新增 `asset_count`。
  - 前端创建页新增确认模式选择，工作台和编辑器素材面板接入真实素材结果。
  - 已回归 `backend/.venv/bin/ruff check backend/app backend/tests`、`backend/.venv/bin/python -m pytest`、`npm run test:unit` 和 `npm run build`。
  - 浏览器验证使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local` 和 Vite 前端完成注册、自动模式创建任务、5 个 Agent 串行完成、文章库展示素材统计、进入编辑器读取 Markdown 与素材列表；截图保存在 `output/browser-qa/ai-core-auto-flow/`。
- 2026-05-20 配图最小真实闭环补充：
  - 新增 `AssetGenerator`，当配图槽 provider 为 `pexels` 且配置 `PEXELS_API_KEY` 时，会调用 Pexels Search API，选择首张候选图并下载到 `GENERATED_ASSETS_DIR`。
  - 未配置 Pexels、Pexels 无结果或下载失败时，生成安全 SVG 概念图文件作为 fallback，不再只写入占位 URL。
  - FastAPI 挂载 `GENERATED_ASSETS_URL_PATH` 静态目录，`Asset.storage_url` 返回 `/generated-assets/{run_id}/{slot_id}.{ext}`，编辑器和素材面板可直接预览真实文件。
  - Vite 本地开发代理新增 `/generated-assets`，避免前端 dev server 下图片 URL 404。
  - 新增后端测试覆盖 Pexels mock 搜索下载、SVG fallback 文件生成和创作 workflow 真实素材文件落盘。
  - 已回归 `backend/.venv/bin/ruff check backend/app backend/tests`、`backend/.venv/bin/python -m pytest`、`npm run test:unit`、`npm run build`，并用 ASGI smoke 验证 `/generated-assets` 静态路径可返回 SVG 文件。
  - 已用隔离 SQLite、`ARTICLE_GENERATION_DISPATCH_MODE=local` 和无 `PEXELS_API_KEY` 的本地浏览器流程验证 SVG fallback：自动创作完成后进入编辑器，页面出现 2 个 `/generated-assets/...svg` 图片预览、素材面板 1 张缩略图，浏览器 console error 为空。
  - 配置真实 `PEXELS_API_KEY` 后补充浏览器验证，发现本地确定性配图计划 fallback 仍固定使用 `svg`，导致未触发 Pexels；已修复为优先尊重 `visual_preference` 中的 `pexels`，并补充回归断言。
  - 真实 Pexels 浏览器复测通过：自动创作完成后 `asset.plan.created`、`asset.slot.started`、`asset.candidates.created` 和 `asset.completed` 均显示 provider 为 `pexels`，数据库 `assets.provider=pexels`、`asset_type=image`、`persistence_status=local_downloaded`，本地生成 `/generated-assets/{run_id}/asset_slot_1.jpg`，编辑器正文预览和素材面板缩略图均可见。

## 已知限制

- 当前已接入 Pexels 下载到本地静态目录和 SVG fallback；尚未接入对象存储上传、图片压缩、素材清理任务和 Nano Banana/Gemini 生图。
- 当前结构化智能体已支持 schema 语义重试；正文流式输出仍主要依赖模型直接生成 Markdown，尚未做正文级语义重写。
- SSE 实时模式当前基于数据库轮询，尚未升级为 Redis Stream 阻塞订阅。
- worker 重启后的 checkpoint 恢复尚未实现，异常时任务会进入 `failed`。
- 前端编辑器当前以 Markdown 预览为主，Tiptap JSON 的完整保存与局部重写接口后续单独扩展。

## 下一步建议

- 配置真实 `PEXELS_API_KEY` 后执行浏览器端到端验证，确认真实图库图片可下载、落库和预览。
- 接入对象存储 provider、图片压缩和过期素材清理，把本地静态目录升级为生产可用持久化链路。
- 增加任务失败后的“重新生成”或“从失败阶段重试”接口。
- 将 SSE 实时通道从 DB polling 升级为 Redis Stream。
- 增加 `AgentExecutionLog` 的管理后台查看页面。
- 增加文章正文编辑保存、导出 Markdown/HTML 和素材包下载接口。
