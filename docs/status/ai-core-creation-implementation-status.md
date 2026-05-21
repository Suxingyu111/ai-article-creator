# AI 核心创作流程实现状态

更新时间：2026-05-21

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
- 实现素材生成与落库：
  - 生成 `Asset` 记录。
  - 最终 Markdown 根据正文段落锚点插入图片引用，不再统一追加到文章顶部或尾部。
  - 当前未配置真实对象存储时使用本地 `/generated-assets` 静态目录保存 Pexels 下载图或 SVG fallback。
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
- 2026-05-20 配图语义匹配与正文内编排补充：
  - 新增正文 Markdown 语义解析，正文生成后会生成 `body_semantic_blocks`，每个段落包含 `section_id`、`paragraph_index`、`target_block_id` 和 `anchor_hash`。
  - 配图规划升级为 `VisualAssetPlan` / `VisualSlotPlan`，配图槽位必须绑定具体正文段落，不再只依赖标题和大纲。
  - 工作流会对模型返回的配图槽做 provider 归一化：即使模型只返回 `pexels`，也会自动追加 `svg` 系统兜底，避免图库候选低匹配时整篇文章无图。
  - Pexels provider 从“搜索后取第一张”升级为候选池模式，默认每个 query 请求 12 张候选，再由 `AssetSelector` 根据段落语义、质量、位置适配和来源信息评分。
  - 新增 `ArticleComposer`，根据段落锚点把最终素材插入对应段落之后；废弃最终 Markdown 统一追加 `## 配图建议` 的旧路径。
  - `assets.metadata_json` 现在保存 `target_block_id`、`paragraph_index`、`anchor_hash`、`visual_intent`、`search_queries`、`match_score` 和 `selected_reason`，便于前端展示和后续排查。
  - 新增 `asset.semantic_blocks.created`、`asset.candidates.scored`、`asset.slot.skipped`、`asset.placement.completed` 事件，前端可追踪语义段落解析、候选评分和正文插入位置。
  - `GET /api/articles/{article_id}/assets` 响应新增 `section_id`、`target_block_id`、`paragraph_index`、`placement_kind`、`match_score` 和 `selected_reason` 顶层字段。
  - 新增后端测试覆盖 Markdown 段落锚点、正文内插入、provider 兜底归一化、Pexels 候选池评分、workflow 真实内联配图和素材接口位置字段。
  - 浏览器验证使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local`、真实创建任务 `run_1c764dd48f414c9bbe3114039d41c3f5`：Pexels 候选评分不足时自动 fallback 到 SVG，生成 3 张与段落语义相关的图片，全部写入 `assets` 并通过 `ArticleComposer` 插入对应段落之后。
  - 验证截图保存在 `output/browser-qa/article-visual-orchestration/`，覆盖腾讯滨海大厦、深圳湾公园和平安金融中心三处正文内联图片。
- 2026-05-20 真实图库配图修复补充：
  - 修复 Pexels 候选采集只使用前两个 query，导致更准确的简化查询无法触发的问题；现在会合并原始 query、去噪后的照片 query、中文关键词翻译 query 和 `must_include` 英文 query。
  - 修复中文段落和 Pexels 英文/中文 alt 的语义打分过低问题，`AssetSelector` 现在支持中文 n-gram、真实图片宽松通过阈值和 query 轻量加权。
  - 增加从段落、配图意图、生成提示、alt 和 caption 推断关键实体的校验逻辑；例如段落要求“老虎/狮子”时，纯斗兽场建筑图即使 query 命中也不能直接通过。
  - 增加动物真实照片的装饰物过滤；候选标题或 alt 命中 `pendant`、`figurine`、`statue`、`wood`、`toy` 等物件词时会显著降分，避免把吊坠、木雕、玩具当成真实动物照片。
  - 修复单个 Pexels 图片下载失败会让整篇创作失败或直接退回 SVG 的问题；现在按候选评分顺序尝试下一个真实图片，全部真实图片失败才 SVG fallback，并写入 `asset.persistence.retried` 事件。
  - 新增后端回归测试覆盖扩展 query 采集、中文语义重叠、关键实体缺失拒绝和真实图片下载失败后的候选重试。
  - 浏览器验证使用隔离 SQLite 后端、真实 `PEXELS_API_KEY`、`ARTICLE_GENERATION_DISPATCH_MODE=local`、任务 `run_efa434853f6e43ee8966787232675ea7`：生成 3 张 Pexels JPG，`assets.provider=pexels`、`asset_type=image`、`storage_url` 均为 `.jpg`，`svg` 数量为 0，浏览器 console error 为 0。
  - 验证截图保存在 `output/browser-qa/pexels-real-image-fix-v2/`，包括 `editor-real-animal-1.png`、`editor-real-animal-2.png`、`editor-real-animal-3.png`，覆盖图 1、图 2、图 3 的正文内联位置和素材面板落库状态。
- 2026-05-21 多来源智能配图服务补充：
  - 新增 `app.services.images` 服务体系，包含 `ImageSearchService` 抽象接口、`ImageServiceRegistry`、`ImageServiceStrategy`、`VisualAssetOrchestrator` 和统一 storage 服务。
  - 新增六类 provider：`PexelsImageSearchService`、`NanoBananaImageService`、`MermaidDiagramService`、`IconifyIconService`、`BingMemeImageService`、`SvgConceptDiagramService`。
  - `ArticleCreationRunner` 的配图生成阶段已从直接调用 `AssetGenerator` 改为调用 `VisualAssetOrchestrator`，runner 不再关心每个 provider 的采集、生成和上传细节。
  - 新增 `ASSET_PROVIDER_MOCK_MODE`，本地验证时六类 provider 都能生成带 provider 标识和段落语义的 SVG 素材，不依赖外部 API key。
  - 新增 `ASSET_STORAGE_BACKEND`，当前支持 `local` 与 `tencent_cos` 两种 storage；生产可通过 COS 配置把最终素材统一上传腾讯云 COS。
  - 新增策略事件 `asset.strategy.decided`、`asset.provider.started`、`asset.provider.failed`、`asset.provider.fallback`、`asset.storage.started`、`asset.storage.completed`，便于前端和排障查看 provider 决策链路。
  - `VisualSlotPlan` 新增 `humor_meme` 类型、`intent_tags`、`risk_level`、`style_preset` 和 `provider_constraints`；`AssetCandidate` 新增 content type、license、provider score 和 risk flags 字段。
  - `visual_preference` 新增 `bing_meme`，旧 `giphy` 会归一到表情包搜索能力；会员权益新增 `meme_search`。
  - 新增后端测试覆盖策略器 provider 决策、六类 provider 本地生成、统一 storage 写入、runner 生成六类素材和段落插入位置。
  - Iconify 真实模式会先通过 `/search` 检索候选，再调用 `/{prefix}/{name}.svg` 获取开源图标 SVG 并做安全清洗；mock 模式继续生成可验证的 Iconify SVG 卡片。
  - 策略器现在会在真实模式下检查 `ai_image_generation` 剩余额度和 `MERMAID_CLI_PATH` 可执行性；Nano Banana 额度为 0 或 Mermaid CLI 不可用时会记录跳过原因并进入 fallback。
  - Pexels 和 Bing 表情包下载现在会拒绝非图片 MIME 响应，避免把 HTML 错误页、拦截页或非图片内容写入素材库。
  - Iconify 真实模式不再把裸图标 SVG 直接插入正文，而是生成包含图标、标题、段落意图、段落摘要和授权 metadata 的语义图标卡片。
  - `assets.metadata_json` 从扁平字段扩展为 `slot`、`strategy`、`candidate`、`provider`、`storage`、`safety` 分层结构，同时保留 `section_id`、`target_block_id`、`paragraph_index`、`match_score` 等前端常用顶层字段。
  - 腾讯云 COS storage 已用 fake client 覆盖对象 key、公开 URL、`Cache-Control`、`ContentType` 和上传 metadata；对象 key 按 `article-assets/users/{user_id}/articles/{article_id}/runs/{run_id}/slots/{slot_id}/{provider}-{asset_id}.{ext}` 生成。
  - 前端工作台已订阅新增策略、provider、候选评分、storage 和正文插入事件，编辑器正文图片预览支持腾讯云 COS / CDN 的 `https://` URL。
  - 素材策略面板现在展示中文 provider 名称、素材类型、存储后端、来源/授权、fallback 链、段落位置、匹配分和选择理由，便于浏览器验收时判断图片为何插入该段落。
  - 新增并回归 `backend/tests/test_multi_source_image_services.py`，覆盖额度/CLI 降级、Iconify 语义卡片、外部下载 MIME 拦截、COS storage 和分层 metadata。
  - 浏览器验证使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local`、`ASSET_PROVIDER_MOCK_MODE=true`、`MAX_ASSET_SLOTS_PER_ARTICLE=6`：任务 `run_aac75d72f5d640acb8c63e9f46911434` 成功生成并落库 6 个 provider 素材，分别插入 `section_1` 第 1/2 段、`section_2` 第 1/2 段、`section_3` 第 1/2 段，最终 Markdown 包含 6 个图片标记。
  - 验证截图保存在 `output/playwright/multi-source-images/`，覆盖新建页六类选择、工作台六类素材落库、编辑器正文内联图片三处视图。
- 2026-05-21 图片来源与降级策略优化补充：
  - 根据 `docs/design/article-image-source-fallback-optimization-design.md` 完成新增图片来源与策略优化实现。
  - `ImageServiceStrategy` 支持 `IMAGE_FALLBACK_POLICY_CONFIG`，可按 `visual_type` 配置 `chain`、`high_risk_chain`、`free_user_chain` 和 `premium_user_chain`；配置存在时覆盖模型返回的 provider 偏好。
  - `ImageServiceStrategy` 支持 `IMAGE_PROVIDER_POLICY_CONFIG` 的 `enabled`、`required_configs` 和 `cost_tier`，用于 provider 启停、配置检查和成本层级记录。
  - 新增真实图库 provider：`UnsplashImageSearchService`、`PixabayImageSearchService`、`OpenverseImageSearchService`；三者均返回统一候选结构、下载最终选中图片、写入 attribution/license metadata。
  - 新增 `OpenAIImageGenerationService`，作为原创生图和图库失败后的高质量 fallback，支持模型、质量、输出格式和 moderation metadata。
  - 新增表情包多源 provider：`LocalMemeTemplateService`、`ImgflipMemeService`、`GiphyMemeService`，并保留 `BingMemeImageService` 作为广义搜索 fallback。
  - Mermaid provider 支持通过 `provider_constraints.render_options.output_format` 输出 `svg`、`png` 或 `pdf`，并保存 `render_options` metadata。
  - 新增 `VisualQualityGate`，对最终候选做图文一致性、版权、安全和重复来源检查；`VisualAssetOrchestrator` 新增 `asset.policy.loaded`、`asset.candidate.rejected` 和 `asset.quality.checked` 事件。
  - `assets.metadata_json` 新增 `policy`、`attribution`、`derivatives` 和 `quality_gate` 分层，保留旧字段兼容前端。
  - `visual_preference` 扩展为支持 `unsplash`、`pixabay`、`openverse`、`openai_image`、`local_meme_template`、`imgflip`、`giphy` 等更多来源；会员权益将新增图库源统一归入 `stock_search`，表情包源统一归入 `meme_search`。
  - 前端新建页新增更多配图偏好选项；素材策略面板新增 provider 中文标签、署名、授权和质量门展示。
  - 新增 `backend/tests/test_image_source_optimization.py`，覆盖配置化 fallback、新 provider mock payload、Unsplash 下载追踪、Mermaid PNG 输出和质量门拒绝逻辑。
  - 已回归 `backend/.venv/bin/ruff check app tests`、`backend/.venv/bin/python -m pytest`（48 passed）、`npm run test:unit`（13 passed）和 `npm run build`。
  - 浏览器最终验收使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local`、`ASSET_PROVIDER_MOCK_MODE=true`、`MAX_ASSET_SLOTS_PER_ARTICLE=13`、`MERMAID_DEFAULT_OUTPUT_FORMAT=png`：任务 `run_f5d7950100bc4a8fb5004dddf0ff9a70` 成功生成并落库 13 个 provider 素材，覆盖 `pexels`、`unsplash`、`pixabay`、`openverse`、`nano_banana`、`openai_image`、`mermaid`、`iconify`、`local_meme_template`、`imgflip`、`giphy`、`bing_meme`、`svg`。
  - 浏览器验收确认 Mermaid 素材以 `image/png` 和 `.png` 文件落库，素材面板展示 `13 类`、授权/署名信息、质量门分数和 provider 降级链；浏览器 console warning 为空。
  - 验收截图和摘要保存在 `output/playwright/image-source-optimization/`：`01-new-run-all-provider-options.png`、`02-workspace-all-providers-completed.png`、`03-editor-assets-quality-attribution.png`、`browser-validation-summary.json`。
  - 验收过程中补充修复：强制补齐用户选择 provider 的槽位覆盖；保留显式 GIPHY/表情包偏好；Iconify、本地表情包模板按受控素材评分；Mermaid mock 模式按 PNG/PDF/SVG 输出真实 MIME 和扩展名；前端 SSE 订阅新增 `asset.policy.loaded`、`asset.candidate.rejected`、`asset.quality.checked`。
- 2026-05-21 人机协作与 AI 编辑增强补充：
  - 根据 `docs/design/article-human-ai-collaboration-extension-design.md` 完成配图方案人工审阅、AI 编辑助手和素材调整首批实现。
  - `ArticleRunCreate` 新增 `asset_plan_review`。开启后，工作流会在 `asset.plan.created` 后进入 `waiting_asset_plan`，写入 `asset.plan.review_required`，不立即生成素材。
  - 新增 `RunStatus.waiting_asset_plan`，新增 `POST /api/articles/runs/{run_id}/resume-asset-plan` 和 `POST /api/articles/runs/{run_id}/asset-plan/revise`。
  - `resume-asset-plan` 会校验任务归属、目标正文 block、provider 权益和槽位数量，保存 `approved_asset_plan` 后进入 `generating_assets` 并继续现有 `VisualAssetOrchestrator` 链路。
  - 新增 `article_assistant_operations` 表和 `ArticleAssistantService`，支持 `optimize`、`rewrite`、`expand`、`shorten`、`change_tone`、`make_title`、`improve_intro`、`improve_conclusion`、`custom` 等 AI 编辑动作。
  - AI 编辑建议默认只生成结构化建议，不直接覆盖正文；调用 `apply` 后创建新的 `ArticleVersion` 并更新 `current_version_id`。
  - 新增 `asset_revisions` 表、`AssetRevisionService` 和 `POST /api/assets/{asset_id}/revise`，支持 `replace_search`、`regenerate`、`edit_image`、`change_provider`、`move`、`detach`。第三方图库素材默认拒绝 `edit_image`，要求改用重新搜索替换。
  - 前端新建页新增“生成方案后人工审阅”开关；工作区新增配图方案审阅面板，可启用/禁用 slot、修改 provider、搜索词、生成提示词、alt、caption 和比例，并支持 AI 重拟方案。
  - 编辑器新增 AI 编辑助手，可点击正文段落后生成优化、压缩、扩写建议，接受后通过后端保存新版本。
  - 素材策略面板新增“换一张”“重新生成”“移除”操作，编辑器页面会调用素材调整接口并刷新素材列表。
  - 新增后端测试 `backend/tests/test_human_ai_collaboration.py`，覆盖配图方案暂停、恢复后继续生成、AI 编辑建议应用为新版本、素材替换和图库图片编辑授权限制。
  - 新增前端组件测试覆盖编辑器 AI 建议生成/应用和素材调整按钮事件。
  - 已回归 `backend/.venv/bin/ruff check app tests`、`backend/.venv/bin/python -m pytest`（52 passed）、`npm run test:unit`（15 passed）和 `npm run build`。
  - 浏览器最终验收使用隔离 SQLite 后端、`DEEPSEEK_API_KEY=`、`ARTICLE_GENERATION_DISPATCH_MODE=local`、`ASSET_PROVIDER_MOCK_MODE=true`、`MAX_ASSET_SLOTS_PER_ARTICLE=4` 和 Vite 前端完成注册、新建任务、开启配图方案人工审阅、调整 provider/caption、确认配图方案、进入编辑器、AI 优化段落、接受建议保存新版本、素材“换一张”并刷新素材列表。
  - 验收任务 `run_2d75e61df61546338b64d212509f9d41` 已进入 `completed`，请求体包含 `asset_plan_review=true`，浏览器 console error 为空。
  - 验收截图和摘要保存在 `output/playwright/human-ai-collaboration/`：`01-asset-plan-review.png`、`02-editor-loaded.png`、`03-assistant-suggestion.png`、`04-assistant-applied.png`、`05-asset-revised.png`、`browser-validation-summary.json`。
  - 验收过程中补充修复：前端全局注册 `ElSwitch` 和 `ElCheckbox`，确保新建页配图方案审阅开关和工作台 slot 启用复选框可正常渲染；浏览器脚本改为使用项目约定的 `data-test` 选择器定位 AI 编辑和素材调整按钮。

## 已知限制

- 当前已接入 Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、本地表情包模板、Imgflip、GIPHY、Bing 表情包、SVG 概念图 provider、策略选择器和本地/COS storage 抽象；真实第三方 provider 在生产环境仍需要配置对应凭证或运行时依赖。
- 当前图片压缩和过期素材清理任务尚未实现。
- 当前结构化智能体已支持 schema 语义重试；正文流式输出仍主要依赖模型直接生成 Markdown，尚未做正文级语义重写。
- SSE 实时模式当前基于数据库轮询，尚未升级为 Redis Stream 阻塞订阅。
- worker 重启后的 checkpoint 恢复尚未实现，异常时任务会进入 `failed`。
- 前端编辑器当前以 Markdown 预览为主，AI 编辑助手已支持段落级建议和版本保存；Tiptap JSON 的完整双向编辑、差异高亮和复杂 block patch 后续继续增强。

## 下一步建议

- 持续优化 Pexels 语义评分策略，引入更强的多模态或大模型复核，让更多高质量真实图库图片通过阈值，同时继续保留 SVG 或生图兜底。
- 接入对象存储 provider、图片压缩和过期素材清理，把本地静态目录升级为生产可用持久化链路。
- 增加任务失败后的“重新生成”或“从失败阶段重试”接口。
- 将 SSE 实时通道从 DB polling 升级为 Redis Stream。
- 增加 `AgentExecutionLog` 的管理后台查看页面。
- 增加文章正文手动编辑保存、导出 Markdown/HTML、素材包下载、AI 建议差异高亮和版本对比回滚。
