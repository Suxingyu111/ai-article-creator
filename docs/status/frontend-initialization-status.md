# 前端项目初始化状态

更新时间：2026-05-22

## 已完成范围

- 初始化 `frontend/` Vue 3 + Vite + TypeScript 项目。
- 引入首版前端依赖：
  - Vue Router：页面路由。
  - Pinia：创作任务状态管理。
  - Element Plus：表单、表格、按钮、标签等基础 UI。
  - Tiptap：正文编辑器骨架。
  - Iconify：配图策略入口图标。
  - Vitest、jsdom、Vue Test Utils：前端单元测试基础。
- 建立页面结构：
  - `/login`：真实登录/注册页。
  - `/articles`：文章库。
  - `/articles/new`：新建创作页。
  - `/workspace/:runId?`：创作工作台。
  - `/editor/:articleId?`：文章编辑页。
  - `/billing`：会员中心。
  - `/settings`：账户设置。
  - `/admin`：真实用户管理后台。
- 建立 `src/api/articleRuns.ts`，对接当前后端初始化阶段的创作任务接口。
- 建立 `src/api/auth.ts`、`src/api/admin.ts` 和 `src/stores/auth.ts`，接入真实注册登录、session 恢复、CSRF、当前用户、账户设置和管理员后台。
- 建立 `src/stores/articleRuns.ts`，封装任务创建、读取、取消、标题恢复、大纲恢复和 SSE 连接。
- 建立 `src/types/articleRuns.ts`，沉淀前端使用的创作任务类型。
- 建立应用壳 `src/layouts/AppShell.vue`，统一侧边导航、顶部状态和内容容器。
- 使用页面路由懒加载，并按组件注册 Element Plus，避免初始化阶段把全部页面和整套组件库打入首包。
- 建立工作台组件：
  - `AgentTimeline`
  - `ArticleEditorPane`
  - `AssetStrategyPanel`
  - `QuotaPanel`
  - `StatusPill`
- Vite 开发服务器默认监听 `5173`，并将 `/api` 和 `/generated-assets` 代理到 `http://127.0.0.1:8000`。
- 增加 `frontend/.env.example`，支持通过 `VITE_API_BASE_URL` 指定后端 API 地址。
- 编辑器页面会按最终 Markdown 的正文顺序内联渲染 `/generated-assets` 和 `https://` 图片，不再把图片集中放到正文顶部；素材策略面板会展示已落库素材缩略图、中文 provider、素材类型、来源/授权、fallback 链、所属章节段落、匹配分和选择理由。
- 编辑器顶部“素材包”按钮已接入 `GET /api/articles/{article_id}/asset-package`，会下载后端生成的 `.zip`，压缩包内包含当前文章生效素材图片。

## 当前业务约束

- 当前登录页已接入真实注册登录，后端已替换固定开发用户 `user_dev`。
- 会员中心的用户计划与额度面板已读取当前用户真实订阅快照和配额。
- 管理后台已接入真实用户列表、禁用/恢复用户和配额补偿。
- 文章库仍为前端样例数据，等待后端文章列表接口接入。
- 创作工作台已预留真实 `runId` 加载和 SSE 连接；当未传入 `runId` 或后端不可用时，会展示样例工作台数据。
- 标题确认和大纲确认已经接入后端初始化 API，但真实 LangGraph resume 尚未由后端实现。
- 编辑器当前完成 Tiptap 骨架、基础排版、生成配图正文内联展示、素材匹配证据展示、Markdown 导出和素材包 ZIP 下载；尚未接入文章版本保存、局部重写、手动素材插入、HTML 导出。
- Tiptap、Iconify 等依赖仍有独立分包体积，后续接入更多编辑器能力时建议继续拆分编辑器和后台模块。

## 涉及模块

- 前端入口：`frontend/src/main.ts`
- 路由：`frontend/src/router/index.ts`
- API 客户端：`frontend/src/api/`
- 状态管理：`frontend/src/stores/articleRuns.ts`、`frontend/src/stores/auth.ts`
- 页面：`frontend/src/views/`
- 布局与组件：`frontend/src/layouts/`、`frontend/src/components/`
- 类型定义：`frontend/src/types/articleRuns.ts`、`frontend/src/types/auth.ts`
- 构建配置：`frontend/vite.config.ts`

## 已执行验证

- `npm run test:unit`
  - 结果：通过，4 个测试文件、9 个测试用例全部通过。
  - 覆盖：认证 API 客户端请求结构、CSRF 请求头、创作任务 API 客户端请求结构、结构化错误抛出、首版页面路由覆盖和路由权限元信息。
- `npm run build`
  - 结果：通过。
  - 覆盖：`vue-tsc` 类型检查和 Vite 生产构建。
- 2026-05-20 配图预览补充验证：
  - 结果：通过。
  - 覆盖：编辑器图片预览、素材面板缩略图、`/generated-assets` 本地代理的类型检查和生产构建。
- 2026-05-20 本地浏览器补充验证：
  - 结果：通过。
  - 覆盖：无 `PEXELS_API_KEY` 时自动创作生成 SVG fallback，编辑器展示正文图片预览，素材面板展示缩略图，浏览器 console error 为空。
- 2026-05-20 配图正文内联展示补充验证：
  - 结果：通过。
  - 覆盖：编辑器按 Markdown 真实位置渲染图片，图片位于目标段落之后；素材面板展示 `section_id`、段落序号、匹配分和选择理由。
  - 浏览器验证使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local`、真实创建任务 `run_1c764dd48f414c9bbe3114039d41c3f5`，生成 3 张正文内联配图，分别插入腾讯滨海大厦、深圳湾公园和平安金融中心对应段落之后。
  - 截图：`output/browser-qa/article-visual-orchestration/editor-inline-figure-tencent.png`、`output/browser-qa/article-visual-orchestration/editor-inline-figure-shenzhenbay.png`、`output/browser-qa/article-visual-orchestration/editor-inline-figure-pingan.png`。
- 2026-05-20 真实 Pexels 图片浏览器补充验证：
  - 结果：通过。
  - 覆盖：真实登录用户创建“老虎和狮子谁更强”文章，编辑器正文按段落内联渲染 3 张 Pexels JPG，素材策略面板显示 `pexels / 已落库`、段落位置和匹配分。
  - 浏览器验证使用隔离 SQLite 后端、真实 `PEXELS_API_KEY`、`ARTICLE_GENERATION_DISPATCH_MODE=local`，任务 `run_efa434853f6e43ee8966787232675ea7` 生成 3 个 `pexels` 图片素材，`svg` 数量为 0，浏览器 console error 为 0。
  - 截图：`output/browser-qa/pexels-real-image-fix-v2/editor-real-animal-1.png`、`output/browser-qa/pexels-real-image-fix-v2/editor-real-animal-2.png`、`output/browser-qa/pexels-real-image-fix-v2/editor-real-animal-3.png`。
- 2026-05-21 多来源配图前端适配：
  - 创建页 `visual_preference` 选项新增 Nano Banana 生图、表情包搜索和 SVG 概念图，旧 `GIPHY` 文案调整为“表情包搜索”。
  - `VisualStrategy` 类型新增 `bing_meme` 并保留 `giphy` 兼容旧值。
  - 素材策略面板从 5 类展示升级为 6 类展示，支持 Pexels、Nano Banana、Mermaid、Iconify、表情包搜索和 SVG 概念图。
  - 工作台 SSE 监听新增 `asset.strategy.decided`、`asset.provider.started`、`asset.provider.failed`、`asset.provider.fallback`、`asset.candidates.scored`、`asset.storage.started`、`asset.storage.completed`、`asset.placement.completed` 等多来源配图事件。
  - 素材缩略图和编辑器正文图片预览现在允许展示任意 `https://` storage URL，以兼容腾讯云 COS / CDN。
  - 素材策略面板已适配后端分层 `metadata`，优先读取 `slot`、`strategy`、`candidate`、`provider`、`storage` 信息，展示“Mermaid 图表 / 流程图 / local”“来源：系统生成”“降级链：mermaid → svg”等可读证据。
  - 新增前端单元测试覆盖多来源素材的 provider 类型、来源、fallback 链和选择理由展示。
  - 浏览器验证使用隔离 SQLite 后端、`ARTICLE_GENERATION_DISPATCH_MODE=local`、`ASSET_PROVIDER_MOCK_MODE=true`、`MAX_ASSET_SLOTS_PER_ARTICLE=6`：真实登录 premium 验收账号创建“AI Agent 工作流、知识库检索与内容创作自动化实践”文章，工作台生成 Pexels、Nano Banana、Mermaid、Iconify、表情包搜索、SVG 六类素材，并全部显示 `已落库`、章节段落和匹配分。
  - 编辑器验证显示 6 张图片按 Markdown 真实位置插入正文段落之后；数据库复核 `markdown_image_count=6`，`providers=[bing_meme, iconify, mermaid, nano_banana, pexels, svg]`。
  - 截图：`output/playwright/multi-source-images/01-new-run-six-providers.png`、`output/playwright/multi-source-images/02-workspace-six-assets.png`、`output/playwright/multi-source-images/03-editor-inline-images.png`。
- 2026-05-22 编辑器素材调整按钮持久化修复：
  - 文章编辑页右侧素材卡片“换一张”“重新生成”“移除”现在会等待 `POST /api/assets/{asset_id}/revise` 应用完成，再重新拉取文章详情和当前素材列表。
  - 按钮提交期间禁用当前素材的三个操作，避免连续点击产生重复 revision 或多条错误提示。
  - 成功提示按动作区分：换图、重新生成、移除分别显示对应反馈；失败时继续展示后端返回的具体错误信息。
  - 前端回归测试已覆盖三个按钮的 action、请求体、当前 `version_id` 传递和刷新行为；已执行 `npm run test:unit`（37 passed）与 `npm run build`。
  - 浏览器验收使用真实生成完成的文章进入编辑器后依次点击三个素材按钮，三次操作均无错误 toast 和 console error；移除后正文图片数和当前素材数均从 1 降为 0。截图：`output/playwright/asset-revision-buttons/generated-editor-after-actions.png`。
- 2026-05-22 编辑器素材调整按钮 MySQL 500 修复：
  - 用户截图中的三个按钮请求体和前端 action 映射是正确的；本次 500 来自后端 `asset_revisions.id` MySQL 列长度小于实际 `assetrev_...` 主键长度。
  - 后端迁移到 `asset_revisions.id=varchar(48)` 后，编辑器无需变更请求体，继续传递当前 `article_id`、`version_id`、`provider_preference` 和 action 即可完成“换一张”“重新生成”“移除”。
  - 已用截图中的真实 article/version/asset 组合验证三个动作均返回 `status=applied`；随后用本地 MySQL 后端和 Vite 前端完成浏览器点击验收，三个按钮请求均为 200，页面不再触发错误 toast。
- 2026-05-22 编辑器素材包 ZIP 下载：
  - “素材包”按钮改为调用 `downloadArticleAssetPackage(articleId)`，通过后端下载当前文章图片 ZIP，不再由前端生成 JSON 清单。
  - 新增 `requestBlob` API 客户端能力，保持 cookie 登录态和结构化错误抛出逻辑，便于下载二进制文件。
  - 前端回归测试已覆盖按钮调用下载接口、创建 `application/zip` Blob 下载链接和释放对象 URL。
  - 已执行 `npm run test:unit`（37 passed）和 `npm run build`；浏览器验收显示编辑页正文 2 张图片，点击“素材包”后下载 `浏览器素材包验证-素材包.zip`，ZIP 内包含 2 张图片，点击后的 console error/warning 和失败请求均为空。
  - 验收截图与下载产物保存在 `output/playwright/asset-package-download/run-hBTY8w/`。
- 浏览器路由验收
  - 结果：通过。
  - 覆盖：真实浏览器打开登录页、普通用户登录/注册、创建文章创作任务、工作台读取真实 run、SSE 显示 `run.created`、账户资料保存、管理员注册、管理员后台用户列表、禁用普通用户、配额补偿、控制台 error 检查。
  - 截图：`output/playwright/user-module-admin.png`。

## 下一步建议

- 补齐文章列表、版本列表、后台指标等后端接口后，将剩余样例数据切换为真实数据。
- 接入真实 Stripe Checkout、Customer Portal 和 webhook 同步后，完善会员中心支付入口。
- 后端完成 Redis Stream SSE 后，增强前端事件去重、断线恢复和任务完成后的连接关闭逻辑。
- 后端完成 LangGraph 工作流后，按真实事件渲染标题候选、大纲增量、正文增量和素材候选。
- 接入版本保存、局部重写、手动素材插入和 HTML 导出。
