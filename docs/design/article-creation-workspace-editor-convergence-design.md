# 创作工作台与文章编辑器一体化设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章生成完成后的图文自动加载、创作工作台完成态编辑器、文章库编辑入口、编辑器功能迁移、文章版本保存和旧编辑页兼容
- 创建日期：2026-05-23
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-23 | Review | 根据用户对创作工作台和独立编辑页的标注反馈创建正式设计方案，覆盖生成完成后自动加载完整图文文章、去掉“进入编辑器”跳转、把编辑页能力并入创作页、文章库编辑入口改到创作页。 |
| v0.2 | 2026-05-23 | Approved | 用户明确要求按当前设计方案文档开始开发实现，首批实现范围覆盖创作页完成态加载最终图文文章、编辑页操作迁移、新旧路由兼容、文章库编辑入口切换和手动保存版本接口。 |

## 1. 背景与问题

### 1.1 背景

当前平台已经具备 AI 图文创作主链路：用户在创作工作台输入选题，后端通过 `ArticleCreationRunner` 生成标题、大纲、正文、配图计划、素材结果，并由 `ArticleComposer` 将最终素材插入到对应段落之后，最后创建 `ArticleVersion`。

前端当前分成两个主要体验：

- `WorkspaceView`：负责创建任务、展示 Agent 时间线、标题确认、大纲编辑、正文流式生成、配图方案审阅、内容质量和配图策略。
- `EditorView`：负责读取已完成文章版本，展示完整 Markdown 图文内容，并提供复制富文本、导出 Markdown、素材包下载和 AI 编辑助手等编辑相关能力。

从真实产品体验看，这种拆分已经出现割裂：用户在创作页看到任务完成后，还要点击“进入编辑器”才能看到真正的完整图文文章。对于用户来说，“生成完成”和“开始修改文章”应当发生在同一个上下文里，而不是跳到另一个页面。

### 1.2 用户反馈

本次设计基于以下明确反馈：

1. 文章生成后，应自动把图片插入到文章中，同时不再展示标题确认和大纲编辑，而是自动加载成包含文字和图片的完整文章内容。
2. 去掉“进入编辑器”按钮。编辑页面的功能应在文章生成完成后加载到创作页面。
3. 用户在文章页面点击“编辑”时，也应进入创作页面进行编辑，而不是进入独立编辑页面。

### 1.3 当前体验问题

当前体验存在四类问题：

- **完成态仍像过程态**：生成完成后，创作页仍展示标题确认、大纲编辑等过程模块，用户难以判断最终内容在哪里。
- **页面跳转打断上下文**：用户必须从工作台跳到独立编辑页，才能复制、导出、查看完整文章和继续修改。
- **编辑能力分散**：复制富文本、导出 Markdown、素材包、AI 编辑助手在 `EditorView`，而内容质量、素材策略和生成事件在 `WorkspaceView`。
- **数据源不够统一**：生成中使用 `store.streamingMarkdown`，完成后编辑页读取 `Article.current_version`。完成态应明确以最终 `ArticleVersion` 为准，前端不应继续用流式内容拼最终稿。

## 2. 设计目标

### 2.1 核心目标

- 将创作工作台升级为“创建、生成、完成、编辑”的统一生命周期页面。
- 文章生成完成后，创作页自动读取最终 `ArticleVersion`，直接展示包含正文和图片的完整文章。
- 生成完成后不再展示标题确认和大纲编辑模块，不再显示“进入编辑器”按钮。
- 将当前编辑页能力迁移到创作页完成态，包括复制富文本、导出 Markdown、素材包下载、AI 段落优化、压缩、扩写和后续保存。
- 文章库点击“编辑”进入创作页完成态编辑器。
- 保留旧 `/editor/:articleId` 链接兼容能力，避免历史链接和测试入口立即失效。
- 明确文章版本保存接口，让用户手动编辑和 AI 编辑都能创建新版本。

### 2.2 非目标

本设计不在首批实现以下能力：

- 多人实时协作、评论、审批流和协同光标。
- 完整重写所有编辑器能力，首批只把当前已有编辑能力稳定迁移到创作页。
- 新增图片 provider 或重做配图质量策略。
- 新增发布到公众号、WordPress、Medium 等外部平台的一键发布。
- 新增复杂版式排版系统。首批仍以当前 Markdown / Tiptap 能力为基础。

## 3. 外部依据与设计约束

### 3.1 Tiptap 内容加载与图片渲染

Context7 查询 Tiptap 官方文档后确认：

- `setContent` 支持在编辑器创建后用字符串、JSON、Fragment 或 ProseMirror Node 替换编辑器内容。
- `setContent` 只会渲染 schema 允许的内容，可通过 `emitUpdate: false` 避免初始化加载触发保存。
- `Image` 扩展负责渲染 `<img>`，默认图片是块级节点，也可配置为 inline。
- `Image` 扩展不负责上传图片，上传和资源管理仍应由平台自己的素材服务处理。

设计约束：

- 完成态编辑器可以基于 `ArticleVersion.content_json` 或转换后的 HTML/JSON 调用 Tiptap `setContent`。
- 图片上传、替换、素材包下载仍走现有 `assets`、`asset_revisions` 和素材服务，不交给 Tiptap 直接处理。
- 文章内图片应优先按块级图文排版处理，caption 可以首批作为图片后的说明段落，后续再升级为自定义 `figure` node。

参考：

- [Tiptap setContent command](https://tiptap.dev/docs/editor/api/commands/content/set-content)
- [Tiptap Image extension](https://tiptap.dev/docs/editor/extensions/nodes/image)

### 3.2 Vue Router 路由兼容

Vue Router 官方文档说明，`<RouterLink>` 和 `router.push` 本质上都可以导航到相同 location，`router.push` 支持 path、name、params、query 和 hash。

设计约束：

- 文章库按钮可以从 `/editor/:articleId` 平滑改为新的创作页编辑路由。
- 旧编辑器路由可以保留为 redirect，不需要立即删除组件文件。
- 新路由应尽量使用命名路由和参数，减少手写 path 出错。

参考：

- [Vue Router Programmatic Navigation](https://router.vuejs.org/guide/essentials/navigation.html)

### 3.3 UX 依据

NN/g 的识别优于回忆原则强调：界面应减少用户从一个位置记住信息再带到另一个位置的负担，相关信息和操作应在需要时可见或容易找回。

NN/g 关于移动图片的建议也强调：图片应提供信息价值，不应只是装饰。对本项目来说，自动插入图片应继续服从内容相关性、质量门和段落锚点，而不是为了页面好看而追加无关图片。

设计约束：

- 编辑操作应留在生成上下文中，减少从创作页跳到编辑页造成的记忆负担。
- 完成态应把文章、图片、质量评分、素材来源和编辑工具放在同一个工作区。
- 自动插图必须沿用 `ArticleComposer`、`VisualQualityGate` 和素材 metadata，不允许前端临时乱插图。

参考：

- [NN/g Recognition Rather Than Recall](https://media.nngroup.com/media/articles/attachments/Heuristic_6_A4_compressed.pdf)
- [NN/g Images on Mobile](https://www.nngroup.com/videos/mobile-images/)

## 4. 当前项目事实

### 4.1 后端事实

当前后端已经具备以下能力：

- `ArticleRun` 已有完整状态机，包括 `created`、`running`、`waiting_title`、`waiting_outline`、`waiting_asset_plan`、`generating_body`、`generating_assets`、`completed`、`failed` 和 `cancelled`。
- `ArticleCreationRunner` 在素材生成阶段调用 `ArticleComposer`，把 `AssetPlacementResult.markdown` 插入到目标段落后。
- `ArticleComposer` 会生成最终 `content_markdown` 和 `content_json.blocks`，其中 image block 包含 `asset_id`、`slot_id`、`section_id`、`after_block_id`、`target_block_id`、`paragraph_index`、`markdown`、`placement_reason` 和 `match_score`。
- 生成完成后，后端创建 `ArticleVersion`，更新 `Article.current_version_id`，设置 `Article.status=completed`，发布 `article.version.created` 和 `run.completed` 事件。
- `GET /api/articles/{article_id}` 可返回文章详情和当前版本。
- `GET /api/articles/{article_id}/assets` 可返回素材列表。
- `GET /api/articles/{article_id}/asset-package` 可打包下载当前文章素材。
- `ArticleAssistantService` 已支持 AI 编辑建议和应用后保存新版本。
- `AssetRevisionService` 已支持单张素材替换、重生成、移除等能力，并能更新文章版本。

### 4.2 前端事实

当前前端已经具备以下能力：

- `WorkspaceView` 负责创建任务、加载 run、订阅 SSE、展示标题候选、大纲编辑、正文流式预览、配图方案审阅、质量面板和素材策略面板。
- `EditorView` 负责加载文章详情、素材列表和 `ArticleEditorPane`，并提供复制富文本、导出 Markdown、素材包下载。
- `ArticleEditorPane` 当前在有 Markdown 内容时主要使用自研 Markdown block 渲染预览；Tiptap 编辑器主要出现在空内容占位场景。
- `ArticleLibraryView` 中生成中的文章进入工作台，已完成文章进入 `/editor/:articleId`。
- `frontend/src/router/index.ts` 当前存在 `/workspace/:runId?` 和 `/editor/:articleId?` 两套入口。
- 根据当前实现状态文档，前端曾为满足阶段性需求将创建任务的 `hitl_mode` 固定为 `required`，但后端 schema 默认值仍支持 `auto`。

### 4.3 当前设计冲突

本次需求与当前前端行为存在一个明确冲突：

- 当前前端默认 `hitl_mode=required`，因此新任务会进入标题确认和大纲编辑。
- 新需求希望文章生成后自动加载完整图文内容，不希望完成后仍看到标题确认和大纲编辑。

本设计的处理原则：

- 默认创作体验应回到自动闭环，即前端默认使用 `hitl_mode=auto`。
- 如果后续仍需要人工审阅标题和大纲，应放在高级设置或内部实验开关中，不作为普通用户默认流程。
- 即使用户显式使用 `hitl_mode=required`，一旦任务进入 `completed`，创作页也必须隐藏标题确认和大纲编辑，只展示最终图文编辑器。

## 5. 总体方案

### 5.1 方案结论

采用“创作页即最终编辑页”的方案。

用户进入创作页后，页面根据当前状态自动切换：

| 状态 | 页面主内容 | 可见操作 |
| --- | --- | --- |
| 创建态 | 选题、风格、配图偏好等创作设定 | 开始生成 |
| 生成态 | Agent 时间线、正文流式预览、质量事件、素材生成事件 | 同步、取消 |
| 人工确认态 | 仅在显式 `hitl_mode=required` 时显示标题或大纲确认 | 确认、反馈、取消 |
| 配图方案审阅态 | 仅在 `asset_plan_review=true` 时显示配图方案表单 | 确认配图、重拟、跳过 |
| 完成态 | 完整图文文章编辑器 | 保存、复制富文本、导出 Markdown、素材包、AI 编辑、素材调整 |
| 失败态 | 失败原因、事件日志和可恢复操作 | 同步、返回、必要时重试 |

完成态必须以 `Article.current_version` 为唯一内容来源，不再使用 `streamingMarkdown` 作为最终稿。

### 5.2 核心数据流

```mermaid
flowchart TD
    Create["用户在创作页创建任务"] --> Run["ArticleRun 创建"]
    Run --> SSE["WorkspaceView 订阅 SSE"]
    SSE --> Body["正文流式预览"]
    Body --> Assets["配图生成与素材落库"]
    Assets --> Compose["ArticleComposer 插入图片"]
    Compose --> Version["创建 ArticleVersion"]
    Version --> VersionEvent["article.version.created"]
    VersionEvent --> LoadArticle["创作页加载 GET /api/articles/{article_id}"]
    LoadArticle --> CompleteEditor["完成态图文编辑器"]
    CompleteEditor --> SaveVersion["保存为新 ArticleVersion"]
    CompleteEditor --> Export["复制 / 导出 / 素材包"]
```

### 5.3 路由收敛

建议将路由调整为显式的 run 和 article 两类入口：

| 路由 | 职责 | 说明 |
| --- | --- | --- |
| `/workspace` | 创建态 | 新建文章入口。 |
| `/workspace/runs/:runId` | 生成态和完成态 | 通过 run 继续查看生成进度，完成后自动加载对应 article。 |
| `/workspace/articles/:articleId` | 已完成文章编辑态 | 从文章库进入，直接加载文章当前版本。 |
| `/workspace/:runId` | 兼容旧 run 路由 | redirect 到 `/workspace/runs/:runId`。 |
| `/editor/:articleId` | 兼容旧编辑器路由 | redirect 到 `/workspace/articles/:articleId`。 |

路由设计原则：

- 新代码优先使用命名路由，例如 `{ name: 'workspace-article', params: { articleId } }`。
- 旧路由保留一个阶段，避免历史链接、测试脚本和用户收藏立即失效。
- `ArticleLibraryView` 的“编辑”按钮改为 `/workspace/articles/:articleId`。
- `WorkspaceView` 内不再提供“进入编辑器”按钮。

## 6. 前端设计

### 6.1 WorkspaceView 职责调整

`WorkspaceView` 从“生成过程页面”升级为“文章创作生命周期页面”。

新增页面模式判断：

```ts
type WorkspaceMode =
  | 'create'
  | 'run_progress'
  | 'hitl_title'
  | 'hitl_outline'
  | 'asset_plan_review'
  | 'completed_editor'
  | 'failed'
```

模式来源：

- 路由无 runId、无 articleId：`create`。
- 路由为 run 且状态未完成：根据 `ArticleRun.status` 显示过程态。
- 路由为 run 且收到 `run.completed`：加载文章详情后进入 `completed_editor`。
- 路由为 article：直接加载文章详情后进入 `completed_editor`。
- run 失败或取消：显示 `failed` 或取消态。

### 6.2 完成态布局

完成态建议继续复用当前三栏结构，但主区域变为编辑器：

```text
顶部：
  标题 / 风格 / 版本 / 状态
  保存 / 复制富文本 / 导出 Markdown / 素材包 / 同步

左侧：
  Agent 时间线或版本历史入口

中间：
  完整图文文章编辑器
  图片按正文真实位置显示
  支持段落选择和 AI 编辑助手

右侧：
  内容质量
  配图策略和素材来源
  图片质量、版权、provider、match_score 等 metadata
```

完成态不再出现：

- 标题确认卡片。
- 大纲编辑卡片。
- 正文流式生成卡片。
- “进入编辑器”按钮。

### 6.3 组件拆分

建议拆分当前 `ArticleEditorPane` 的职责：

| 组件 | 职责 |
| --- | --- |
| `ArticleStreamingPreview.vue` | 只负责生成中的 Markdown 流式预览，不承担最终编辑。 |
| `ArticleFinalEditor.vue` | 完成态真实图文编辑器，接收 article、version、assets，负责 Tiptap 内容加载、选区、AI 编辑、手动保存。 |
| `ArticleEditorToolbar.vue` | 复制富文本、导出 Markdown、素材包、保存、同步等按钮。 |
| `ArticleAssistantPanel.vue` | AI 建议生成、对比、接受、拒绝。当前可先从 `ArticleEditorPane` 中抽出。 |
| `ArticleAssetInspector.vue` | 展示当前文章生效素材和 metadata，并提供换图、重生成、移除等入口。 |

首批实现可以不一次性拆到最细，但最终方向应是：

- 流式预览和最终编辑器分开。
- 工具栏和业务动作分开。
- AI 编辑建议面板从正文渲染中分离。

### 6.4 内容加载策略

完成态编辑器按以下优先级加载内容：

1. 优先使用 `Article.current_version.content_json.blocks` 转换为 Tiptap JSON。
2. 如果 `content_json` 不完整，则使用 `content_markdown` 转 HTML 后调用 `editor.commands.setContent(html, { emitUpdate: false })`。
3. 如果文章无当前版本，则展示“最终稿尚未同步完成”，允许点击同步。

图片加载策略：

- 图片 URL 允许 `/generated-assets/` 和 `https://`，兼容本地生成资源、COS、CDN 和外部存储 URL。
- 图片 alt、caption、provider、match_score、版权和来源从 `content_json.blocks` 与 `assets.metadata` 中读取。
- 图片无法加载时，显示占位状态和素材 metadata，不阻塞文本编辑。
- 首批不允许在编辑器中直接上传本地图片；换图、重生成和移除继续调用素材调整接口。

### 6.5 编辑与保存

当前 `ArticleEditorPane` 已支持 AI 建议应用后创建新版本，但缺少“普通手动编辑保存”接口。完成态编辑器需要补齐保存路径。

前端保存行为：

- 用户编辑内容后，页面显示未保存状态。
- 点击保存时，提交当前编辑器内容、当前 Markdown 导出结果、当前版本 id。
- 保存成功后刷新 `article.current_version_id` 和 `current_version`。
- 如果后端返回版本冲突，则提示用户刷新或另存为基于最新版本的新修改。

建议前端状态：

```ts
interface ArticleWorkspaceEditorState {
  article: ArticleDetail | null
  assets: ArticleAsset[]
  dirty: boolean
  saving: boolean
  lastSavedVersionId: string | null
  loadSource: 'run_completed' | 'article_route' | 'manual_sync'
}
```

### 6.6 文章库入口

`ArticleLibraryView` 调整：

- 生成中的文章：进入 `/workspace/runs/:latest_run_id`，按钮文案为“进度”。
- 已完成文章：进入 `/workspace/articles/:articleId`，按钮文案为“编辑”。
- 草稿文章：如果有当前版本，进入 `/workspace/articles/:articleId`；如果只有未完成 run，则进入 run 页面。
- 已归档文章：不提供编辑，保留删除或恢复能力，具体以后单独设计。

### 6.7 旧 EditorView 处理

首批不建议直接删除 `EditorView`，而是分三步退场：

1. 阶段一：`/editor/:articleId` redirect 到 `/workspace/articles/:articleId`，`EditorView` 暂时保留但不再作为导航目标。
2. 阶段二：测试和文档全部迁移到创作页完成态。
3. 阶段三：删除 `EditorView` 或改为极薄兼容组件。

这样可以避免一次性删除导致旧测试、手工链接和浏览器验收脚本全部失效。

## 7. 后端与接口设计

### 7.1 完成态读取

现有接口基本满足完成态加载：

- `GET /api/articles/{article_id}`
- `GET /api/articles/{article_id}/assets`
- `GET /api/articles/{article_id}/asset-package`

需要明确前端行为：

- 收到 `article.version.created` 后，可先记录 `article_id` 和 `version_id`。
- 收到 `run.completed` 后，调用文章详情接口读取最终版本。
- 如果 `article.version.created` 已有 `version_id`，但详情接口短暂未返回当前版本，应允许短暂重试。

### 7.2 手动保存版本接口

建议新增接口：

```http
POST /api/articles/{article_id}/versions
```

权限：

- 必须登录。
- 必须携带 CSRF。
- 只能保存当前用户自己的文章。
- 管理员不绕过文章所有权，除非后续单独设计管理员代编辑能力。

请求体：

```json
{
  "base_version_id": "version_xxx",
  "title": "2026年，你的工作会被AI取代吗？",
  "content_markdown": "# 标题\n\n正文...",
  "content_json": {
    "type": "document",
    "blocks": []
  },
  "save_reason": "manual_edit"
}
```

字段说明：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `base_version_id` | string | 是 | 用户开始编辑时基于的版本 id，用于冲突检测。 |
| `title` | string | 否 | 如编辑器允许改标题，则同步更新文章标题和版本标题。 |
| `content_markdown` | string | 是 | Markdown 导出结果，用于复制、导出、兼容和后端搜索。 |
| `content_json` | object | 否 | 编辑器结构化内容。首批可以允许为空，但长期应作为编辑器主存储。 |
| `save_reason` | enum | 是 | `manual_edit`、`ai_assistant`、`asset_revision`、`autosave`。首批只开放 `manual_edit`。 |

成功响应：

```json
{
  "article_id": "article_xxx",
  "version_id": "version_xxx",
  "version_no": 3,
  "status": "completed"
}
```

错误响应：

| HTTP | code | detail |
| --- | --- | --- |
| 404 | `article_not_found` | 文章不存在或无权访问。 |
| 409 | `version_conflict` | 当前文章已存在更新版本，请刷新后再保存。 |
| 422 | `invalid_article_content` | 文章内容为空或结构不合法。 |
| 403 | `csrf_required` | 缺少或无效 CSRF token。 |

### 7.3 版本冲突规则

保存时建议执行：

1. 读取文章当前版本。
2. 校验 `payload.base_version_id == article.current_version_id`。
3. 如果不一致，返回 `409 version_conflict`，同时在 `extra` 中给出 `current_version_id`。
4. 如果一致，创建新 `ArticleVersion`，递增 `version_no`。
5. 更新 `Article.current_version_id`、`Article.title`、`Article.status` 和 `updated_at`。

这样可以避免用户在旧版本上保存时覆盖 AI 编辑助手、素材调整或另一个标签页刚保存的新版本。

### 7.4 与现有 AI 编辑和素材调整接口的关系

本设计不替换现有接口：

- `POST /api/articles/{article_id}/assistant-actions`
- `POST /api/articles/{article_id}/assistant-actions/{suggestion_id}/apply`
- `POST /api/assets/{asset_id}/revise`

调整原则：

- AI 编辑建议应用后仍可复用现有保存新版本逻辑。
- 手动保存接口提供普通编辑兜底。
- 后续可以把 AI 编辑应用、素材调整应用和手动保存统一收敛到 `ArticleVersionService.create_version()`，减少版本写入重复逻辑。

## 8. 状态机与事件处理

### 8.1 完成事件处理

`articleRuns` store 当前已经消费 `article.version.created` 和 `run.completed`。需要增强：

```ts
if (event.event === 'article.version.created') {
  this.completedArticleId = event.data.article_id
  this.completedVersionId = event.data.version_id
}

if (event.event === 'run.completed') {
  this.currentRun.status = 'completed'
  this.completedArticleId = event.data.article_id
  this.completedVersionId = event.data.version_id
  await this.loadCompletedArticle(event.data.article_id)
}
```

实现时应注意 Pinia action 内是否允许直接 await 前端 API。若不适合，可由 `WorkspaceView` watch `store.currentRun.status` 和 completed metadata 后加载文章。

### 8.2 过程态隐藏规则

标题确认、大纲编辑和正文流式预览应按状态显示：

| 模块 | 显示条件 |
| --- | --- |
| 标题确认 | `run.status === 'waiting_title'` 且 `hitl_mode === 'required'`。 |
| 大纲编辑 | `run.status === 'waiting_outline'` 且 `hitl_mode === 'required'`。 |
| 正文流式预览 | `run.status` 为 `generating_body` 或 `generating_assets`，且未进入完成态。 |
| 配图方案审阅 | `run.status === 'waiting_asset_plan'`。 |
| 完成态编辑器 | `article.current_version` 存在，或 run 已完成并可加载 article。 |

特别规则：

- `run.status === 'completed'` 时，无论 `hitl_mode` 是什么，都不显示标题确认和大纲编辑。
- 如果用户从文章库直接进入，页面不需要加载 run 才能编辑文章；有 `latest_run_id` 时可附带展示历史事件。

### 8.3 同步按钮

完成态保留“同步”按钮，但语义调整为：

- run 页面：刷新 run 状态和文章详情。
- article 页面：刷新文章详情和素材列表。
- 如果 SSE 已断开但任务其实完成，同步按钮可以把页面推进到完成态。

## 9. 内容模型与编辑器模型

### 9.1 短期模型

首批以 `content_markdown` 为导出和兼容格式，以 `content_json.blocks` 辅助恢复图片和段落 metadata。

编辑器加载流程：

```text
ArticleVersion.content_json.blocks
-> 转换为 Tiptap doc 或 HTML
-> editor.commands.setContent(..., { emitUpdate: false })
-> 用户编辑
-> 导出 Markdown + Tiptap JSON
-> 保存新 ArticleVersion
```

如果短期内 Markdown 到 Tiptap JSON 转换成本过高，可先保留现有 block 渲染预览，完成“创作页一体化”和“编辑功能迁移”，再在后续批次升级为真 Tiptap 双向编辑。

### 9.2 长期模型

长期应让 `content_json` 成为编辑器主存储：

```json
{
  "type": "doc",
  "content": [
    {
      "type": "heading",
      "attrs": {
        "level": 1,
        "block_id": "title"
      }
    },
    {
      "type": "paragraph",
      "attrs": {
        "block_id": "intro_p1",
        "anchor_hash": "..."
      }
    },
    {
      "type": "image",
      "attrs": {
        "src": "https://...",
        "alt": "配图说明",
        "asset_id": "asset_xxx",
        "slot_id": "slot_1",
        "caption": "图注"
      }
    }
  ]
}
```

长期收益：

- AI 编辑助手能按 block id 精准应用 patch。
- 图片移动、删除、替换可以直接操作 image node。
- 版本对比和回滚更稳定。
- Markdown 导出成为视图层能力，不再作为编辑器唯一事实源。

### 9.3 Markdown 兼容

即使长期使用 Tiptap JSON，也必须继续保留 Markdown：

- 用户需要导出 Markdown。
- 后端测试和质量检查更容易读取纯文本。
- 现有 `ArticleComposer` 和素材插入逻辑已经稳定输出 Markdown。
- 外部平台发布通常需要 Markdown 或 HTML。

因此保存新版本时应同时保存：

- `content_json`：编辑器结构。
- `content_markdown`：导出和兼容。

## 10. 用户体验细节

### 10.1 生成完成后的自动切换

当任务完成：

1. 页面顶部状态变为“已完成”。
2. 主区域自动从流式预览切换到完整图文编辑器。
3. 首屏滚动位置建议保留在文章开头或自动定位到最终稿标题。
4. 出现复制、导出、素材包和保存按钮。
5. 不出现“进入编辑器”按钮。
6. 不出现标题确认和大纲编辑。

如果文章加载失败：

- 显示“文章已生成，最终稿同步中”。
- 提供“同步”按钮。
- 后台可做短暂重试。

### 10.2 顶部按钮设计

完成态顶部按钮建议：

| 按钮 | 条件 | 行为 |
| --- | --- | --- |
| 保存 | 内容 dirty | 调用保存版本接口。 |
| 复制富文本 | 有正文 | 复制 HTML 和纯文本。 |
| 导出 Markdown | 有正文 | 下载 `.md` 文件。 |
| 素材包 | 有素材 | 下载 `.zip`。 |
| 同步 | 始终可用 | 重新读取文章、素材和必要 run 状态。 |
| 取消 | 仅生成中 | 取消 run。完成态不显示。 |

### 10.3 文章库点击编辑

文章库点击“编辑”后：

- 用户进入 `/workspace/articles/:articleId`。
- 页面标题仍展示文章标题、风格、版本。
- 页面主区域直接显示完整编辑器。
- 如果该文章有 `latest_run_id`，左侧可展示“最近一次生成过程”或提供“查看生成过程”入口。

### 10.4 高级人工确认

如果保留人工标题/大纲确认，建议放到高级设置：

- 默认不展示。
- 用户主动展开后可选择“生成前人工确认标题和大纲”。
- 该设置对应 `hitl_mode=required`。
- 即使开启，完成态仍自动切换到最终图文编辑器。

若产品决定彻底删除标题和大纲人工确认，则可在后续实现中进一步移除前端入口，后端 resume 接口先保留兼容。

## 11. 兼容与迁移策略

### 11.1 兼容旧链接

旧链接处理：

- `/editor/:articleId`：重定向到 `/workspace/articles/:articleId`。
- `/workspace/:runId`：重定向到 `/workspace/runs/:runId`。

保留周期：

- 至少保留一个开发迭代周期。
- 相关测试、文档、截图和人工操作路径全部迁移后，再考虑删除旧组件。

### 11.2 测试迁移

现有 `EditorView.test.ts` 中有价值的断言迁移到：

- `WorkspaceView.test.ts`
- `ArticleFinalEditor.test.ts`
- `ArticleEditorToolbar.test.ts`

应保留一组轻量测试覆盖 `/editor/:articleId` redirect。

### 11.3 文档迁移

实现时必须同步更新：

- `docs/api/ai-core-creation-api.md`：如果新增版本保存接口或变更路由行为涉及接口。
- `docs/status/frontend-initialization-status.md`：记录创作页完成态编辑器、文章库编辑入口、旧编辑器路由兼容。
- `docs/status/ai-core-creation-implementation-status.md`：记录生成完成后自动加载完整图文文章的实现状态和验证结果。

## 12. 分批实施计划

### 12.1 第一批：创作页完成态加载

目标：

- `WorkspaceView` 在 `run.completed` 后自动加载文章详情和素材列表。
- 完成态隐藏标题确认、大纲编辑、正文流式卡片和“进入编辑器”按钮。
- 完成态在创作页中展示当前 `ArticleEditorPane` 或临时 `ArticleFinalEditor`。

主要改动：

- 增强 `articleRuns` store 或 `WorkspaceView` 的完成事件处理。
- 新增完成态 article/assets 本地状态。
- 复用 `getArticle`、`listArticleAssets`。
- 调整页面条件渲染。

验收：

- 自动生成完成后，页面不出现“标题确认”“大纲编辑”“进入编辑器”。
- 页面直接显示包含图片的完整文章。
- 图片按 `ArticleComposer` 输出位置展示。

### 12.2 第二批：路由和文章库入口收敛

目标：

- 新增 `/workspace/runs/:runId` 和 `/workspace/articles/:articleId`。
- 文章库“编辑”进入创作页文章编辑态。
- `/editor/:articleId` 兼容重定向。

主要改动：

- 更新 `frontend/src/router/index.ts`。
- 更新 `ArticleLibraryView`。
- 更新 route 单元测试。

验收：

- 文章库点击已完成文章的“编辑”，进入创作页完成态。
- 手动访问旧 `/editor/:articleId`，会进入新的创作页编辑态。
- 生成中任务仍能进入进度页。

### 12.3 第三批：编辑页能力迁移

目标：

- 将复制富文本、导出 Markdown、素材包下载迁移到创作页完成态。
- AI 编辑助手在创作页完成态可用。
- 素材调整按钮在创作页完成态可用。

主要改动：

- 从 `EditorView` 抽出工具栏和下载逻辑。
- 整理 `ArticleEditorPane` props 和事件。
- 将 `handleAssistantApplied`、素材刷新逻辑放入完成态容器。

验收：

- 完成态复制富文本成功或给出降级提示。
- 导出 Markdown 文件内容包含正文和图片 Markdown。
- 素材包下载调用后端 zip 接口。
- AI 优化段落并应用后，当前版本刷新。

### 12.4 第四批：手动保存版本接口

目标：

- 用户手动编辑后可以保存为新版本。
- 版本冲突可被明确提示。

主要改动：

- 新增后端 `POST /api/articles/{article_id}/versions`。
- 新增 `ArticleVersionCreateRequest`。
- 抽取 `ArticleVersionService` 或复用现有服务写入逻辑。
- 前端完成态 editor 接入 dirty/save 状态。
- 同步 API 文档。

验收：

- 手动修改正文后保存，`Article.current_version_id` 更新。
- `GET /api/articles/{article_id}/versions` 能看到新版本。
- 基于旧 `base_version_id` 保存返回 `409 version_conflict`。

### 12.5 第五批：Tiptap 真编辑器升级

目标：

- 让完成态从 Markdown 预览升级为 Tiptap 可编辑图文结构。
- 支持图片 node、caption、段落 block id、AI patch 和素材调整稳定映射。

主要改动：

- `content_json.blocks` 转 Tiptap doc。
- Tiptap doc 转 Markdown。
- 图片 node attrs 保留 `asset_id`、`slot_id`、`target_block_id` 和 `anchor_hash`。
- AI 编辑助手改为基于 Tiptap selection/block id。

验收：

- 用户可直接编辑正文。
- 保存后的 Markdown 和页面展示一致。
- AI 编辑助手能稳定替换选中段落。
- 图片替换或移除后，编辑器内容和文章版本一致。

## 13. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| 完成事件到达时文章版本尚未可读 | 页面短暂空白或误报失败 | 收到 `run.completed` 后做短暂重试，并保留手动同步按钮。 |
| 旧 `/workspace/:runId` 与新嵌套路由冲突 | 路由匹配错误 | 新增显式路由时把更具体的 `/workspace/runs/:runId`、`/workspace/articles/:articleId` 放在兼容路由之前。 |
| 当前前端默认 `hitl_mode=required` 与新体验冲突 | 用户仍被标题/大纲确认打断 | 前端默认改为 `auto`，人工确认放高级设置；完成态始终隐藏确认模块。 |
| `ArticleEditorPane` 当前不是真正 Tiptap 双向编辑 | 首批无法完整支持手动编辑保存 | 分批推进，先完成页面收敛，再升级 `ArticleFinalEditor` 的 Tiptap 数据模型。 |
| 手动保存覆盖其他版本 | 用户修改丢失 | 使用 `base_version_id` 做冲突检测，冲突时返回 `409 version_conflict`。 |
| 图片加载失败 | 完整文章视觉不完整 | 显示占位和素材 metadata，允许重新生成或换图。 |
| 旧编辑页测试大量失效 | 实现成本上升 | 先保留 redirect，逐步迁移测试断言。 |
| 完成态右侧信息过多 | 编辑体验拥挤 | 右侧面板可折叠，移动端优先隐藏到抽屉或下方区域。 |

## 14. 验收标准

### 14.1 功能验收

- 用户创建文章任务后，生成完成时创作页自动切换到完整图文文章。
- 完成态不再展示标题确认、大纲编辑和“进入编辑器”按钮。
- 完整文章中的图片来自最终 `ArticleVersion.content_markdown/content_json`，不是前端临时拼接。
- 图片按 `ArticleComposer` 结果插入到对应段落后。
- 完成态可以复制富文本。
- 完成态可以导出 Markdown。
- 完成态可以下载素材包。
- 完成态可以使用 AI 编辑助手并保存新版本。
- 文章库中已完成文章点击“编辑”进入创作页完成态。
- 旧 `/editor/:articleId` 链接仍可访问并跳转到新体验。

### 14.2 接口验收

- 新增版本保存接口时，接口文档同步更新。
- 保存新版本必须校验文章所有权。
- 保存新版本必须校验 `base_version_id`。
- 版本冲突返回 `409 version_conflict`。
- 文章详情接口能返回最新 `current_version`。

### 14.3 测试验收

后续实现时建议执行：

```bash
cd frontend && npm run test:unit -- WorkspaceView.test.ts ArticleLibraryView.test.ts routes.test.ts
cd frontend && npm run build
cd backend && python -m pytest tests/test_articles_api.py tests/test_article_runs.py
```

如果新增版本保存接口，应补充后端测试：

- 成功保存新版本。
- 非本人文章返回 404。
- 版本冲突返回 409。
- 空内容返回 422。

浏览器验收建议覆盖：

1. 注册或登录用户。
2. 创建自动生成任务。
3. 等待 `run.completed`。
4. 确认创作页自动显示完整图文文章。
5. 检查页面不包含“标题确认”“大纲编辑”“进入编辑器”。
6. 检查图片 `complete=true` 且 `naturalWidth/naturalHeight > 0`。
7. 点击复制富文本、导出 Markdown、素材包。
8. 从文章库点击“编辑”，确认进入同一创作页编辑态。
9. 访问旧 `/editor/:articleId`，确认重定向或兼容加载。

## 15. 文件影响范围

预计实现会涉及：

| 文件 | 变更类型 | 说明 |
| --- | --- | --- |
| `frontend/src/router/index.ts` | 修改 | 新增显式 workspace run/article 路由，保留旧路由 redirect。 |
| `frontend/src/views/WorkspaceView.vue` | 修改 | 增加完成态文章加载和编辑器布局，隐藏过程态模块。 |
| `frontend/src/views/ArticleLibraryView.vue` | 修改 | 已完成文章编辑入口改到创作页。 |
| `frontend/src/views/EditorView.vue` | 修改或退场 | 改为兼容 redirect 或薄封装。 |
| `frontend/src/components/ArticleEditorPane.vue` | 拆分或修改 | 区分流式预览与完成态编辑器。 |
| `frontend/src/api/articles.ts` | 修改 | 新增保存版本接口。 |
| `frontend/src/types/articles.ts` | 修改 | 新增版本保存请求类型和冲突响应辅助类型。 |
| `backend/app/api/routes/articles.py` | 修改 | 新增手动保存版本接口。 |
| `backend/app/schemas/articles.py` | 修改 | 新增 `ArticleVersionCreateRequest`。 |
| `backend/app/services/articles.py` | 修改或新增服务 | 创建文章版本、冲突检测、更新当前版本。 |
| `docs/api/ai-core-creation-api.md` | 实现后修改 | 同步新增或变更接口说明。 |
| `docs/status/frontend-initialization-status.md` | 实现后修改 | 记录前端入口与完成态编辑器进度。 |
| `docs/status/ai-core-creation-implementation-status.md` | 实现后修改 | 记录端到端生成完成自动编辑体验和验证结果。 |

## 16. 待确认项

1. 是否彻底移除普通用户可见的标题确认和大纲编辑，还是保留在高级设置中。本设计推荐保留高级开关，但默认隐藏并使用 `hitl_mode=auto`。
2. 首批完成态编辑器是否先复用当前 Markdown 预览加 AI 编辑能力，还是直接投入 Tiptap 双向编辑升级。本设计推荐先完成页面和路由收敛，再升级真编辑器。
3. 旧 `/editor/:articleId` 保留多久。本设计推荐至少保留一个开发迭代周期。

## 17. 后续迭代记录

| 日期 | 迭代内容 | 状态 | 说明 |
| --- | --- | --- | --- |
| 2026-05-23 | 初版设计 | Review | 待用户确认是否按本文档进入实现。 |
| 2026-05-23 | 首批实现 | Approved | 已进入开发实现，首批按“先页面和路由收敛，再补版本保存接口”的路线落地。 |
