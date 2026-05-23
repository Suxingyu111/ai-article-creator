# 文章创作入口与任务生命周期设计方案

## 文档状态

- 状态：Review
- 适用项目：AI 图文创作平台
- 适用范围：首页创作入口、创作工作台初始态、标题和大纲确认、文章列表进度入口、文章编辑入口、SSE 订阅边界、多文章并行创作体验
- 创建日期：2026-05-23
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-23 | Review | 根据用户反馈创建正式设计方案，明确首页、创作页、文章列表、任务进度页和文章编辑页的职责边界，解决从文章列表点击编辑后误进入自动创作过程的问题。 |

## 1. 背景与问题

### 1.1 用户反馈

用户当前遇到的核心问题是：没有点击创作页里的开始创作，也没有主动新建创作任务，只是从文章列表页面点击文章编辑，进入创作页面后却自动显示智能体创作过程，像是系统擅自开始了创作。

用户期望的真实逻辑是：

1. 登录后直接进入首页。
2. 用户在首页输入选题并点击开始创作后，只跳转到创作初始空白页，并预填选题。
3. 用户在创作页面显式点击开始创作后，进入标题和大纲选择流程。
4. 用户选择完标题和大纲后，才开始正文和配图生成，并在文章列表中显示正在创作状态。
5. 用户刷新创作页面时，应继续显示当前正在查看的文章或任务。
6. 用户点击导航栏上的页面入口时，应进入对应页面的初始状态，而不是沿用上一次查看的文章或任务。
7. 用户可以同时发起多个文章创作，并能从文章列表分别查看不同文章的创作进度。
8. 创作完成后的文章应从文章列表进入编辑状态，而不是再次进入创作过程。

### 1.2 当前代码事实

当前项目已经具备以下事实基础：

- 首页 `HomeView` 会把用户输入的选题通过 query 带到 `/workspace`。
- 路由已经拆出 `/workspace`、`/workspace/runs/:runId`、`/workspace/articles/:articleId`。
- `WorkspaceView` 在无 `runId`、无 `articleId` 时显示创建态。
- `WorkspaceView` 加载 `/workspace/articles/:articleId` 时，会读取文章详情和素材。
- 当前 `WorkspaceView` 对文章路由使用 `loadArticle(articleId, { loadLatestRun: true })`，因此会根据 `latest_run_id` 继续加载 run。
- 当前 `loadRunContext` 在 run 未完成时会连接 `EventSource`，导致“打开文章编辑”看起来像自动开始创作。
- Pinia `articleRuns` store 中的 `currentRun` 会跨路由保留；如果进入 `/workspace` 时没有清理，可能让创建态被上一次 run 状态污染。
- 后端 `POST /api/articles/runs` 会创建 `Article` 和 `ArticleRun`，并按派发模式启动或入队创作任务。
- 后端 `GET /api/articles/{article_id}` 和 `GET /api/articles/runs/{run_id}` 应保持读取语义，不应创建任务、扣额度或派发 worker。

### 1.3 根因判断

本问题不是简单的按钮文案问题，而是页面职责和副作用边界混在一起：

- **路由身份不够严格**：`/workspace/articles/:articleId` 本应表示查看或编辑一篇文章，但当前会顺带追踪 `latest_run_id`。
- **读取行为带了进度副作用**：打开文章详情后自动连接 run 的 SSE，使用户感觉系统擅自启动了创作。
- **Store 状态没有按入口清理**：顶部导航进入 `/workspace` 时，旧的 `currentRun` 仍可能影响 `isCreationMode`。
- **文章状态和任务状态展示不够细**：文章列表只有 `generating` 和 `completed` 等粗状态，无法表达“待确认标题”“待确认大纲”“生成中”“已完成编辑”等不同入口。

## 2. 设计目标

### 2.1 核心目标

- 将“导航”“读取”“创建任务”“启动生成”“订阅进度”拆成清晰的动作边界。
- 首页输入选题只负责进入创作初始页，不创建任务。
- 创作页的显式按钮才可以创建任务、扣额度、启动标题和大纲候选生成。
- 用户确认标题和大纲后，才进入正文和配图生成，并在文章列表中展示为正在创作。
- 文章详情编辑入口只加载文章内容，不自动连接创作事件流。
- run 进度入口才订阅 SSE，并负责展示正在创作的过程。
- 顶部导航进入创作页时必须显示创作初始态，不能复用上一次文章或任务上下文。
- 支持多个文章并行创作，文章列表提供每篇文章独立的进度入口。

### 2.2 非目标

本设计不在当前批次解决以下能力：

- 多人协作编辑、审批流和评论系统。
- 复杂任务队列监控后台。
- 多版本并排对比编辑器。
- 内容发布到微信公众号、WordPress、Medium 等外部平台。
- 完整重写 AI 工作流编排引擎。
- 重新设计图片 provider、质量门和素材生成策略。

## 3. 外部依据与设计约束

### 3.1 Vue Router 路由语义

Vue Router 官方文档说明，`router.push` 和 `<RouterLink>` 都支持使用 named route、params、query 和 redirect。官方也建议在同一组件被不同动态参数复用时，监听具体 `route.params` 字段，而不是依赖组件重新 mounted。

设计约束：

- `/workspace`、`/workspace/runs/:runId`、`/workspace/articles/:articleId` 必须有明确的互斥语义。
- 新代码优先使用 named routes 和 params，例如 `{ name: 'workspace-run', params: { runId } }`。
- 监听路由变化时只监听具体参数，并在入口切换时清理不属于当前入口的临时状态。

参考：

- [Vue Router Programmatic Navigation](https://router.vuejs.org/guide/essentials/navigation.html)
- [Vue Router Dynamic Route Matching](https://router.vuejs.org/guide/essentials/dynamic-matching.html)

### 3.2 Pinia 状态清理

Pinia 官方文档提供 `$reset()` 用于将 store 恢复到初始状态。当前项目也可以实现更细粒度的 `resetWorkspaceTransient()`，只清理当前 run、事件流、流式正文、标题候选、大纲候选和素材计划，不清理用户态或全局缓存。

设计约束：

- 从顶部导航进入 `/workspace` 时，必须清理创作工作台的运行态上下文。
- 从 `/workspace/articles/:articleId` 切换到另一个 article 时，必须断开旧 run 的 `EventSource`。
- 从 `/workspace/runs/:runId` 切换到另一个 run 时，必须断开旧 run 的 `EventSource`，再连接新 run。

参考：

- [Pinia StoreWithState $reset](https://pinia.vuejs.org/api/pinia/interfaces/StoreWithState.html)

### 3.3 FastAPI 后台任务语义

FastAPI `BackgroundTasks` 适合在响应返回后执行任务；本项目在本地模式下使用它继续执行创作流程，在 arq 模式下则入队 worker。无论哪种模式，后台任务都只能由显式写接口触发。

设计约束：

- 只有 `POST /api/articles/runs`、`POST /api/articles/runs/{run_id}/resume-title`、`POST /api/articles/runs/{run_id}/resume-outline`、`POST /api/articles/runs/{run_id}/resume-asset-plan` 等写接口可以触发后续生成。
- `GET /api/articles/{article_id}`、`GET /api/articles/runs/{run_id}`、`GET /api/articles/runs/{run_id}/events` 不能创建新 run，不能扣额度，不能派发新 worker。

参考：

- [FastAPI Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)
- [FastAPI StreamingResponse](https://fastapi.tiangolo.com/advanced/custom-response/)

### 3.4 SSE 连接边界

MDN 文档说明，`EventSource` 在连接断开时默认会自动重连，除非客户端调用 `.close()`。因此，只有真正需要实时进度的页面才应创建 `EventSource`。

设计约束：

- `/workspace/runs/:runId` 可以连接 SSE。
- `/workspace/articles/:articleId` 默认不能连接 SSE。
- run 进入 `completed`、`failed` 或 `cancelled` 后，前端必须关闭 `EventSource`。
- 用户离开 run 进度页时，前端必须关闭 `EventSource`。

参考：

- [MDN Using server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)

### 3.5 HTTP 安全方法语义

RFC 9110 将 `GET` 定义为 safe method，客户端访问资源时不应预期服务端发生状态变化。系统可以记录访问日志，但不能把读取页面当作创建、删除、扣费或派发任务的触发器。

设计约束：

- 页面刷新、浏览器预取、用户打开文章详情和文章列表刷新都只能产生读取行为。
- 任何会消耗额度、创建文章、启动 AI、修改文章状态的动作都必须走显式写接口，并需要 CSRF 保护。

参考：

- [RFC 9110 HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110)

## 4. 核心设计原则

### 4.1 路由即页面意图

| 路由 | 页面意图 | 允许的副作用 |
| --- | --- | --- |
| `/` | 首页选题输入 | 无，只保存输入框本地状态。 |
| `/workspace` | 创作初始页 | 无，允许读取会员权益和预填 query topic。 |
| `/workspace/runs/:runId` | 查看某个创作任务进度 | 允许读取 run、读取文章、订阅当前 run SSE。 |
| `/workspace/articles/:articleId` | 查看或编辑已有文章 | 只允许读取文章和素材，不自动订阅 SSE。 |
| `/articles` | 文章列表 | 只允许读取列表；手动删除走显式 archive 写接口。 |

### 4.2 按钮才是动作

用户能够产生状态变化的动作必须来自清晰按钮：

| 用户动作 | 触发接口 | 状态变化 |
| --- | --- | --- |
| 首页输入选题后点击开始创作 | 无，仅 `router.push` | 进入 `/workspace?topic=...`。 |
| 创作页点击生成标题和大纲 | `POST /api/articles/runs` | 创建 run，扣额度，生成标题候选。 |
| 标题确认 | `POST /api/articles/runs/{run_id}/resume-title` | 保存标题选择，进入大纲候选或大纲确认。 |
| 大纲确认并开始正文生成 | `POST /api/articles/runs/{run_id}/resume-outline` | 文章进入生成中，正文和配图开始生成。 |
| 查看生成进度 | 无，仅路由进入 run 页 | 读取 run 并订阅 SSE。 |
| 编辑已完成文章 | 无，仅路由进入 article 页 | 读取文章当前版本和素材。 |

### 4.3 文章生命周期和 run 生命周期分离

`Article` 表示用户最终管理的文章实体，`ArticleRun` 表示一次 AI 创作过程。两者关联但不能混为一个页面状态。

建议保留当前 `ArticleStatus` 的基本枚举，但在展示层增加更细的派生状态：

| Article.status | latest_run.status | 列表展示 | 主按钮 |
| --- | --- | --- | --- |
| `draft` | `created`、`waiting_title` | 待选标题 | 继续选择 |
| `draft` | `waiting_outline` | 待定大纲 | 继续选择 |
| `generating` | `running`、`generating_body`、`generating_assets` | 正在创作 | 进度 |
| `completed` | `completed` | 已完成 | 编辑 |
| `draft` 或 `generating` | `failed` | 生成失败 | 查看问题 |
| `draft` 或 `generating` | `cancelled` | 已取消 | 查看 |
| `archived` | 任意 | 已删除 | 恢复或查看，首批可不实现恢复 |

如果后续需要更精确的数据库状态，可以新增 `ArticleStatus.planning`。首批建议先保持数据库兼容，用列表响应中的派生字段承载细分状态。

## 5. 推荐用户流程

### 5.1 登录和首页入口

```mermaid
flowchart TD
    Login["用户登录成功"] --> Home["进入首页 /"]
    Home --> Input["输入选题"]
    Input --> HomeStart["点击首页开始创作"]
    HomeStart --> Workspace["跳转 /workspace?topic=选题"]
    Workspace --> Blank["显示创作初始页，预填选题"]
```

规则：

- 登录成功默认进入 `/`。
- 首页点击开始创作只做路由跳转，不调用创建任务接口。
- `/workspace?topic=...` 只预填选题输入框。
- 用户刷新 `/workspace?topic=...` 时继续显示初始页和预填选题。

### 5.2 创作页创建任务和确认流程

```mermaid
flowchart TD
    Workspace["创作初始页"] --> StartRun["点击生成标题和大纲"]
    StartRun --> CreateRun["POST /api/articles/runs"]
    CreateRun --> TitleCandidates["标题候选"]
    TitleCandidates --> ConfirmTitle["确认标题"]
    ConfirmTitle --> OutlineCandidates["大纲候选"]
    OutlineCandidates --> ConfirmOutline["确认大纲并开始正文生成"]
    ConfirmOutline --> Generating["正文和配图生成中"]
    Generating --> Completed["生成完成，加载文章当前版本"]
```

规则：

- 创作页按钮文案建议从“确定并开始生成”调整为“生成标题和大纲”。
- 标题确认和大纲确认是普通用户可理解的决策节点。
- 大纲确认后才将文章列表展示为“正在创作”。
- 如果用户在标题或大纲阶段离开，文章列表应显示“待选标题”或“待定大纲”，按钮为“继续选择”。

### 5.3 文章列表查看多个创作任务

```mermaid
flowchart TD
    ArticleList["文章列表"] --> RowA["文章 A 正在创作"]
    ArticleList --> RowB["文章 B 待定大纲"]
    ArticleList --> RowC["文章 C 已完成"]
    RowA --> ProgressA["/workspace/runs/runA 查看进度"]
    RowB --> ProgressB["/workspace/runs/runB 继续确认"]
    RowC --> EditorC["/workspace/articles/articleC 编辑"]
```

规则：

- 文章列表不直接订阅所有 run 的 SSE，避免多个长连接和状态混乱。
- 文章列表默认通过 `GET /api/articles` 获取每篇文章的派生展示状态。
- 列表可以手动刷新，也可以后续做低频轮询，首批不强制实时刷新。
- 每行按钮根据派生状态决定去 run 页面还是 article 页面。

### 5.4 刷新页面与导航栏行为

| 场景 | 期望行为 |
| --- | --- |
| 刷新 `/workspace` | 显示创作初始页。 |
| 刷新 `/workspace?topic=...` | 显示创作初始页并预填选题。 |
| 刷新 `/workspace/runs/:runId` | 继续显示当前 run 的进度或确认节点。 |
| 刷新 `/workspace/articles/:articleId` | 继续显示当前文章编辑页。 |
| 点击顶部导航“创作” | 进入新的 `/workspace` 初始页，并清理旧 run/article 运行态。 |
| 点击顶部导航“文章库” | 进入 `/articles` 列表，按当前筛选加载列表。 |

### 5.5 已完成文章编辑

```mermaid
flowchart TD
    ArticleList["文章列表"] --> CompletedRow["已完成文章"]
    CompletedRow --> EditButton["点击编辑"]
    EditButton --> ArticleRoute["/workspace/articles/:articleId"]
    ArticleRoute --> LoadArticle["GET /api/articles/{article_id}"]
    ArticleRoute --> LoadAssets["GET /api/articles/{article_id}/assets"]
    LoadArticle --> Editor["展示完整图文编辑器"]
    LoadAssets --> Editor
```

规则：

- 已完成文章编辑页不自动调用 `GET /api/articles/runs/{run_id}`。
- 已完成文章编辑页不自动连接 `/events?follow=true`。
- 如果文章详情里存在 `latest_run_id`，只作为可选信息展示，不作为自动加载触发器。
- 如果文章状态不是 `completed`，文章页应展示提示和显式按钮“查看生成进度”。

## 6. 路由设计

### 6.1 路由表

| 路由 name | path | 页面模式 | 数据加载 |
| --- | --- | --- | --- |
| `home` | `/` | 首页 | 不加载创作任务。 |
| `workspace` | `/workspace` | 创作初始页 | 读取会员权益，可从 query 预填 topic。 |
| `workspace-run` | `/workspace/runs/:runId` | run 进度页或确认页 | 读取 run；非终态连接 SSE；终态加载 article。 |
| `workspace-article` | `/workspace/articles/:articleId` | 文章编辑页 | 读取 article 和 assets；默认不读取 run。 |
| `articles` | `/articles` | 文章列表 | 读取文章列表和派生展示状态。 |
| `editor` | `/editor/:articleId?` | 旧链接兼容 | redirect 到 `workspace-article` 或 `articles`。 |

### 6.2 导航规则

建议所有新跳转使用 named route：

```ts
router.push({ name: 'workspace', query: { topic } })
router.push({ name: 'workspace-run', params: { runId } })
router.push({ name: 'workspace-article', params: { articleId } })
```

原因：

- Vue Router 文档明确说明，使用 path 时 params 会被忽略；named route 可以让 router 自动处理编码和参数拼接。
- 当前页面模式由 route name 和 params 共同决定，更易写测试。

### 6.3 入口模式判定

`WorkspaceView` 建议显式计算入口模式：

| 条件 | mode |
| --- | --- |
| `route.name === 'workspace'` | `create` |
| `route.name === 'workspace-run' && runId` | `run` |
| `route.name === 'workspace-article' && articleId` | `article` |

不建议继续使用 `!run.value` 参与创建态判断。创建态应只由路由意图决定，不能被 Pinia 残留状态影响。

## 7. 前端状态设计

### 7.1 Store 职责拆分

建议在 `articleRuns` store 中增加明确的临时状态清理动作：

| 动作 | 清理范围 | 使用场景 |
| --- | --- | --- |
| `disconnectEvents()` | 关闭当前 EventSource | 离开 run 页、终态、切换 run。 |
| `resetRunTransient()` | 当前 run、事件、流式正文、标题候选、大纲、素材计划、错误 | 进入 `/workspace` 初始页或 `/workspace/articles/:articleId`。 |
| `prepareForRun(runId)` | 关闭旧连接，清理事件，再加载 run | 进入 `/workspace/runs/:runId`。 |
| `replaceEventSnapshot(events)` | 用完成态摘要事件替换运行中事件 | 完成文章编辑页需要展示质量摘要时。 |

### 7.2 WorkspaceView 加载策略

| mode | mounted 或参数变化时 | 是否连接 SSE |
| --- | --- | --- |
| `create` | `resetRunTransient()`，预填 query topic，读取会员权益 | 否 |
| `run` | `prepareForRun(runId)`，读取 run；非终态连接 SSE | 是，仅非终态 |
| `article` | `resetRunTransient()`，读取 article 和 assets | 否 |

### 7.3 SSE 生命周期

```mermaid
stateDiagram-v2
    [*] --> Disconnected
    Disconnected --> Connecting: enter workspace-run
    Connecting --> Connected: EventSource opened
    Connected --> Disconnected: route leaves run page
    Connected --> Disconnected: run.completed
    Connected --> Disconnected: run.failed
    Connected --> Disconnected: run.cancelled
    Connected --> Connected: temporary network reconnect
```

规则：

- 进入 `workspace-run` 才允许创建 `EventSource`。
- `workspace-article` 不创建 `EventSource`。
- 每次创建新 `EventSource` 前必须先关闭旧连接。
- 终态事件到达后立即关闭连接，避免浏览器自动重连导致重复回放。

## 8. 后端接口设计

### 8.1 保持现有写接口语义

现有接口继续作为创作副作用入口：

| 接口 | 语义 |
| --- | --- |
| `POST /api/articles/runs` | 创建文章和 run，扣减额度，生成标题候选和大纲候选的起点。 |
| `POST /api/articles/runs/{run_id}/resume-title` | 保存标题选择，继续生成或确认大纲。 |
| `POST /api/articles/runs/{run_id}/resume-outline` | 保存大纲选择，正式进入正文和配图生成。 |
| `POST /api/articles/runs/{run_id}/cancel` | 用户显式取消 run。 |

建议在后续实现中确认：

- `POST /api/articles/runs` 支持幂等键，避免双击或网络重试创建多个任务。
- `POST /api/articles/runs` 创建后的 `Article.status` 可以先保持 `draft`。
- `resume-outline` 成功后再将 `Article.status` 置为 `generating`。
- `run.completed` 后将 `Article.status` 置为 `completed`。
- `run.failed` 后文章保留为 `draft` 或 `generating`，但列表派生状态展示为生成失败。

### 8.2 文章列表响应增强

建议在 `GET /api/articles` 列表项中增加派生字段，保持旧字段兼容：

```ts
type ArticleListActionKind =
  | "continue_title"
  | "continue_outline"
  | "view_progress"
  | "edit"
  | "view_failed"
  | "view_cancelled";

interface ArticleListItem {
  id: string;
  title: string | null;
  topic: string;
  status: "draft" | "generating" | "completed" | "archived";
  current_version_id: string | null;
  latest_run_id: string | null;
  latest_run_status?: string | null;
  display_status?: string;
  progress_percent?: number | null;
  action_kind?: ArticleListActionKind;
  asset_count: number;
  updated_at: string;
}
```

派生逻辑：

| latest_run_status | display_status | progress_percent | action_kind |
| --- | --- | --- | --- |
| `waiting_title` | 待选标题 | 10 | `continue_title` |
| `waiting_outline` | 待定大纲 | 25 | `continue_outline` |
| `running` | 正在准备 | 35 | `view_progress` |
| `generating_body` | 正文生成中 | 55 | `view_progress` |
| `generating_assets` | 配图生成中 | 80 | `view_progress` |
| `completed` | 已完成 | 100 | `edit` |
| `failed` | 生成失败 | null | `view_failed` |
| `cancelled` | 已取消 | null | `view_cancelled` |

首批也可以只在前端根据 `status` 和 `latest_run_id` 粗略派生；但为了支持多文章并行和一致按钮文案，推荐由后端返回派生字段。

### 8.3 文章详情响应约束

`GET /api/articles/{article_id}` 可以继续返回 `latest_run_id`，但不应返回需要前端自动追踪的暗示字段。前端若需要展示“查看生成进度”按钮，可使用：

```ts
interface ArticleDetail {
  id: string;
  status: ArticleStatus;
  current_version_id: string | null;
  current_version: ArticleVersionRead | null;
  latest_run_id: string | null;
  latest_run_status?: string | null;
}
```

规则：

- 当 `status === "completed"` 且有 `current_version`，文章页直接进入编辑器。
- 当 `status !== "completed"` 且有 `latest_run_id`，文章页展示只读提示和“查看生成进度”按钮。
- 文章页不自动调用 run 详情，也不自动连接 SSE。

### 8.4 幂等创建

建议前端在创建 run 时生成 `client_request_id` 或请求头 `Idempotency-Key`：

```json
{
  "topic": "2026年AI如何改变工作方式",
  "article_style": "default",
  "visual_preference": ["pexels", "mermaid", "iconify", "svg"],
  "hitl_mode": "required",
  "asset_plan_review": false,
  "client_request_id": "create_20260523_..."
}
```

后端按 `user_id + client_request_id` 建唯一约束或幂等记录：

- 第一次请求正常创建 run。
- 短时间内重复请求返回同一个 run。
- 请求体不一致时返回 `409 idempotency_conflict`。

这是防止双击和网络重试产生多篇重复文章的关键保护。

## 9. UI 与交互文案

### 9.1 按钮文案

| 位置 | 建议文案 | 行为 |
| --- | --- | --- |
| 首页 | 开始创作 | 进入 `/workspace?topic=...`，不创建任务。 |
| 创作初始页 | 生成标题和大纲 | 创建 run 并进入标题候选。 |
| 标题确认区 | 确认标题 | 保存标题，继续大纲。 |
| 大纲确认区 | 确认大纲并开始正文生成 | 正式进入正文和配图生成。 |
| 文章列表待选标题 | 继续选择 | 进入 run 页。 |
| 文章列表生成中 | 进度 | 进入 run 页。 |
| 文章列表已完成 | 编辑 | 进入 article 页。 |

### 9.2 创作初始页

创作初始页应保持轻量，重点是选题输入和必要设置：

- 选题输入框。
- 文章风格。
- 配图偏好。
- 配图方案是否审阅。
- 主按钮：生成标题和大纲。

不应显示上一次任务的标题、大纲、Agent 时间线或正文内容。

### 9.3 进度页

run 进度页按状态显示：

- `waiting_title`：标题候选和标题确认。
- `waiting_outline`：大纲候选和大纲确认。
- `running`、`generating_body`、`generating_assets`：Agent 时间线、正文流式预览、素材事件、质量事件。
- `completed`：加载最终文章版本，进入完成态编辑器。
- `failed`：失败原因、已完成事件、返回文章列表、重试入口。
- `cancelled`：取消状态和返回入口。

### 9.4 文章编辑页

文章编辑页应强调“当前文章内容”，而不是创作过程：

- 完整图文文章编辑器。
- 复制富文本。
- 导出 Markdown。
- 素材包下载。
- AI 编辑建议。
- 素材调整。
- 可选显示最后一次创作任务摘要，但不自动展开事件流。

如果文章仍未完成，展示：

- 当前文章还在生成或等待确认。
- 当前状态标签。
- 按钮：查看生成进度。
- 按钮：返回文章列表。

## 10. 多文章并行创作设计

### 10.1 并发模型

用户可以创建多个 run，但并发执行仍应受会员权益和后台队列限制：

- 免费用户可以有较低并发数。
- VIP 用户可以有更高并发数。
- 管理员可绕过普通额度限制，但仍受系统级 worker 限流。
- 后端已有 `VIP_MAX_CONCURRENT_RUNS` 等配置时，应复用现有会员策略。

### 10.2 前端体验

- 文章列表作为多个 run 的入口。
- 每个进行中的文章有独立的“进度”按钮。
- 同一浏览器同一时间只订阅当前打开的 run。
- 切换到另一个 run 时，关闭旧 EventSource 并连接新 EventSource。
- 列表页不展示实时 token，只展示粗粒度进度。

### 10.3 后端一致性

- 每个 run 只更新自己的 `article_id`。
- `Article.latest_run_id` 可以继续通过查询最新 run 得到，或后续冗余字段优化。
- 同一篇文章首批不建议允许多个 active run 同时修改当前版本。
- 如果未来支持同一文章多次重写，应引入 `run_purpose` 或 `generation_kind` 区分 `initial_create`、`rewrite`、`asset_revision`。

## 11. 数据和状态机

### 11.1 推荐状态流

```mermaid
stateDiagram-v2
    [*] --> HomeTopic: 首页输入选题
    HomeTopic --> WorkspaceDraft: 跳转 workspace
    WorkspaceDraft --> RunCreated: 点击生成标题和大纲
    RunCreated --> WaitingTitle: 标题候选生成完成
    WaitingTitle --> WaitingOutline: 用户确认标题
    WaitingOutline --> Generating: 用户确认大纲
    Generating --> GeneratingAssets: 正文完成，进入配图
    GeneratingAssets --> Completed: 文章版本创建
    Generating --> Failed: 生成失败
    GeneratingAssets --> Failed: 配图失败且无法降级
    WaitingTitle --> Cancelled: 用户取消
    WaitingOutline --> Cancelled: 用户取消
    Completed --> ArticleEditor: 进入文章编辑
```

### 11.2 Article 与 Run 状态写入建议

| 阶段 | Run.status | Article.status |
| --- | --- | --- |
| 创建 run 后 | `created` 或 `running` | `draft` |
| 标题待确认 | `waiting_title` | `draft` |
| 大纲待确认 | `waiting_outline` | `draft` |
| 正文生成 | `generating_body` | `generating` |
| 配图生成 | `generating_assets` | `generating` |
| 完成版本创建 | `completed` | `completed` |
| 失败 | `failed` | 保持 `draft` 或 `generating`，列表派生为失败 |
| 取消 | `cancelled` | 保持 `draft` 或 `generating`，列表派生为取消 |

## 12. 实施方案

### 12.1 前端改造

| 文件 | 改造点 |
| --- | --- |
| `frontend/src/router/index.ts` | 确认三个 workspace 路由使用 name，旧路由继续 redirect。 |
| `frontend/src/views/HomeView.vue` | 首页只跳转 `/workspace?topic=...`，不创建 run。 |
| `frontend/src/views/WorkspaceView.vue` | 用 route name 计算 `mode`；`create` 模式清理 run 状态；`article` 模式不加载 latest run；`run` 模式才连接 SSE。 |
| `frontend/src/stores/articleRuns.ts` | 增加 `resetRunTransient()` 或等价方法；确保连接新 SSE 前关闭旧 SSE。 |
| `frontend/src/views/ArticleLibraryView.vue` | 根据 `action_kind` 或派生状态显示“继续选择”“进度”“编辑”“查看问题”。 |
| `frontend/src/types/articles.ts` | 增加 `latest_run_status`、`display_status`、`progress_percent`、`action_kind` 可选字段。 |

### 12.2 后端改造

| 文件 | 改造点 |
| --- | --- |
| `backend/app/schemas/articles.py` | 为 `ArticleListItem` 增加派生状态字段；可为 `ArticleDetail` 增加 `latest_run_status`。 |
| `backend/app/services/articles.py` | 查询 latest run 时返回 status，并计算 `display_status`、`progress_percent`、`action_kind`。 |
| `backend/app/services/article_runs.py` | 确认创建 run、确认标题、确认大纲时的 Article.status 写入时机。 |
| `backend/app/schemas/article_runs.py` | 如采用幂等键，则增加 `client_request_id` 字段。 |
| `backend/app/services/article_runs.py` | 如采用幂等键，则实现 `user_id + client_request_id` 幂等创建。 |

### 12.3 文档更新

执行实现时必须同步：

- `docs/api/ai-core-creation-api.md`
  - 更新 `GET /api/articles` 列表项新增字段。
  - 更新 `GET /api/articles/{article_id}` 可选新增字段。
  - 更新 `POST /api/articles/runs` 幂等键规则。
- `docs/status/frontend-initialization-status.md`
  - 记录首页、工作台、文章列表和文章编辑入口的新行为。
- `docs/status/ai-core-creation-implementation-status.md`
  - 记录 run 生命周期、文章状态展示和 SSE 边界变化。

## 13. 测试与验收

### 13.1 前端单元测试

必须覆盖：

- 首页输入选题后只调用 `router.push`，不调用 `createArticleRun`。
- `/workspace?topic=...` 显示初始页并预填选题。
- 点击顶部导航“创作”后，`WorkspaceView` 显示初始页，不展示旧 run。
- `/workspace/articles/:articleId` 只调用 `getArticle` 和 `listArticleAssets`，不调用 `getArticleRun`，不创建 `EventSource`。
- `/workspace/runs/:runId` 对非终态 run 创建 `EventSource`。
- run 终态后关闭 `EventSource`。
- 文章列表对 `waiting_title`、`waiting_outline`、`generating_body`、`completed`、`failed` 展示正确按钮。

### 13.2 后端测试

必须覆盖：

- `GET /api/articles` 返回 `latest_run_status` 和派生 action。
- `GET /api/articles/{article_id}` 不派发 worker。
- `GET /api/articles/runs/{run_id}` 不派发 worker。
- `POST /api/articles/runs` 仍是唯一创建任务入口。
- 如实现幂等键，重复 `client_request_id` 返回同一 run。
- 标题和大纲确认前，文章不会展示为正文生成中。
- 大纲确认后，文章列表展示为正在创作。

### 13.3 浏览器验收

建议至少做 5 条浏览器路径：

1. 登录后进入首页，输入选题，点击开始创作，确认只进入 `/workspace?topic=...` 初始页，没有请求 `POST /api/articles/runs`。
2. 在创作页点击生成标题和大纲，确认进入标题候选，不直接进入正文生成。
3. 确认标题和大纲后，文章列表显示正在创作，按钮为进度。
4. 文章生成中从文章列表点击进度，进入对应 run 页并看到该 run 的实时进度。
5. 文章完成后从文章列表点击编辑，进入 `/workspace/articles/:articleId`，只加载文章内容，不自动显示智能体执行过程，不自动连接 SSE。

验收时需要检查浏览器 Network：

- 首页跳转不出现 `POST /api/articles/runs`。
- 文章编辑入口不出现 `/events?follow=true`。
- run 进度入口才出现 `/events?follow=true`。
- 离开 run 进度入口后 EventSource 关闭。

## 14. 风险与边界

### 14.1 旧数据兼容

历史文章可能已经有 `latest_run_id`，但文章完成态编辑页不能因此自动连接 SSE。旧数据只影响状态展示，不影响页面副作用。

### 14.2 失败任务的文章归属

如果 run 失败，文章可能没有当前版本。列表必须允许用户查看失败原因，而不是把用户带到空编辑器。首批可提供“查看问题”和“返回列表”，后续再加“基于同一选题重新生成”。

### 14.3 多 run 修改同一文章

首批不建议同一篇文章同时存在多个 active run。后续若支持重写或再生成，应明确 run 类型和版本写入策略，避免两个 run 同时更新 `Article.current_version_id`。

### 14.4 自动模式与人工确认模式

本设计以用户提出的“选择标题和大纲后才开始创作”为默认体验，因此建议前端默认使用 `hitl_mode=required` 或引入新的分阶段创建体验。若产品仍保留 `hitl_mode=auto`，必须通过明确开关表达“自动确认标题和大纲”，不能让普通用户误以为还有人工选择节点。

## 15. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-23 | v0.1 | 创建文档，等待用户审核。 |
