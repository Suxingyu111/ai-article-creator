# 文章风格预设与多风格生成设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：新建创作时的文章风格选择、默认风格、风格化标题/大纲/正文/配图生成、风格质量门、多风格多版本扩展预留
- 创建日期：2026-05-22
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-22 | Review | 创建文章风格预设与多风格生成正式设计方案，覆盖风格预设、接口字段、后端解析、5 个智能体接入、前端交互、测试验收和多风格扩展路径。 |
| v0.2 | 2026-05-22 | Approved | 用户明确要求按当前设计方案完整实现，设计进入执行状态；首期采用单选文章风格、默认智能风格和可选语气覆盖，二期预留多风格多版本。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经实现 AI 图文创作核心链路。用户输入选题后，系统通过 5 个智能体串行生成标题、大纲、正文、配图分析和最终素材，并通过 SSE 展示实时进度。当前创建任务的输入已经包含 `topic`、`audience`、`tone`、`target_platform`、`expected_length`、`visual_preference`、`hitl_mode` 和 `asset_plan_review`。

其中 `tone` 目前是自由文本，只能表达模糊语气，例如“专业但易懂”“亲切自然”。它无法稳定约束标题钩子、文章结构、正文节奏、段落密度、案例比例、结尾方式和配图叙事角色。因此，当用户希望同一个选题可以生成“实用方法型”“深度分析型”“故事洞察型”等不同风格文章时，仅靠 `tone` 不足以形成可控、可测试、可复用的产品能力。

本方案在现有 5 个智能体链路上增加结构化文章风格预设。用户可以在新建创作时选择一种文章风格；如果不选择，则使用默认智能风格。系统根据选题、读者、平台、风格预设和可选语气覆盖生成标题、文章结构、正文内容和配图方案。

### 1.2 核心目标

- 在新建创作页提供几种明确、可理解、可选择的文章风格。
- 用户不选择风格时保持当前默认体验，自动使用 `default` 风格。
- 将文章风格从前端标签升级为后端结构化 `style_profile`，确保标题、大纲、正文、配图和质量门使用同一份风格事实。
- 保持现有 `article_runs`、5 个智能体、SSE、HITL、配图编排和文章版本链路，不另起任务模型。
- 首期支持单个任务选择一个风格，稳定生成一篇完整文章。
- 预留多风格多版本能力：后续支持用户一次选择多个风格，系统生成多篇风格变体或多个版本。
- 保证历史任务可复现：每次运行保存当时使用的风格快照，而不是只保存风格 ID。

### 1.3 非目标

首期不实现以下能力：

- 不一次性生成多个风格版本。多风格批量生成会影响额度扣减、并发限制、版本归属和前端对比界面，放入二期。
- 不支持用户自定义完整风格模板。首期只允许选择系统内置风格，并保留 `tone` 作为轻量覆盖。
- 不把风格选择和会员权益绑定。除非后续产品明确要求，否则所有用户都可选择文章风格；配图 provider 权益仍按现有会员规则执行。
- 不新增数据库列。首期将 `article_style` 和 `style_profile_snapshot` 保存在 `ArticleRun.input_json` 与 `ArticleVersion.content_json` 中。
- 不改变现有 `hitl_mode` 语义。自动模式和人工确认模式继续沿用当前状态机。

## 2. 当前项目事实

### 2.1 后端现状

当前创作任务入口为 `POST /api/articles/runs`，请求模型为 `ArticleRunCreate`。后端会：

- 创建 `Article` 与 `ArticleRun`。
- 将请求参数写入 `ArticleRun.input_json`。
- 检查会员权益和 `visual_preference` provider 权限。
- 扣减 `article_generation` 配额。
- 写入 `run.created` 事件。
- 按 `ARTICLE_GENERATION_DISPATCH_MODE` 派发 `generate_article_run`。

当前 AI 主链路为：

```text
ArticleRunService
-> ArticleCreationRunner
-> EditorialPlanner
-> title_agent
-> outline_agent
-> body_agent
-> asset_analysis_agent
-> VisualAssetOrchestrator / asset_generation_agent
-> ArticleComposer
-> ArticleVersion
```

当前已有能力包括：

- `EditorialPlanner.build_brief()` 会基于用户输入构建 `EditorialBrief`。
- 标题、大纲和配图计划通过 Pydantic schema 校验。
- 正文使用流式 Markdown 生成，并通过 `body.delta` 推送。
- 配图分析基于正文语义段落生成 `VisualAssetPlan`。
- `VisualAssetOrchestrator` 已支持多 provider、fallback、候选评分、质量门和存储。
- `ArticleVersion.content_json` 已保存最终 Markdown、素材结果和质量报告。

### 2.2 前端现状

当前 `NewCreationView` 已提供：

- 选题。
- 目标读者。
- 语气。
- 发布平台。
- 期望字数。
- 配图偏好。
- 确认模式。
- 配图方案人工审阅开关。

当前前端类型 `ArticleRunCreateRequest` 与后端字段基本一一对应。新增文章风格时，应优先沿这条类型和 API 调用链扩展。

### 2.3 设计约束

- 设计文档必须标记状态。本方案当前为 `Review`，实现前需要用户确认。
- API 行为变化后必须同步 `docs/api/`。
- 用户可见功能完成后必须同步 `docs/status/`。
- 不自动执行 `git commit`、`git push`、创建 PR 或部署。
- 本仓库后续扩展应继续沿 `article_runs`、`article_run_events`、`ArticleRunService`、`WorkspaceView`、`ArticleLibraryView`、`EditorView` 这条骨架推进。

## 3. 外部依据与设计原则

### 3.1 Prompt 设计依据

OpenAI prompt engineering 建议在提示中明确目标、上下文、输出格式、长度、语气和约束。文章风格如果只作为“用户选择了某个标签”传给模型，执行不稳定；必须拆成结构化规则，并分别注入标题、大纲、正文和配图阶段。

因此，本方案不把风格实现为单句 prompt，而是实现为 `style_profile`。

### 3.2 内容质量依据

Google Search Central 的 people-first content 原则强调内容应服务真实读者，提供有用、可靠、令人满意的信息，而不是制造空泛内容或只服务流量。文章风格预设必须帮助用户更好地表达选题，而不是鼓励标题党、无依据承诺或同质化模板。

因此，每个风格都必须包含质量边界，例如：

- 深度分析型不能编造数据和强因果结论。
- 观点评论型允许观点鲜明，但必须交代边界和反方视角。
- 轻松口语型可以更自然，但不能强行玩梗或降低可信度。

### 3.3 Voice 与 Tone 依据

内容设计中的 voice 通常保持品牌一致，tone 会随场景调整。当前项目的产品 voice 可以保持“清晰、可信、对读者有帮助”，而文章 tone 和结构由 `article_style` 调整。`tone` 字段仍可存在，但应作为风格内的轻量覆盖，而不是替代风格预设。

### 3.4 FastAPI / Pydantic 依据

Context7 查询 FastAPI 文档后确认，当前项目继续使用 Pydantic `BaseModel`、`Field`、`Literal`、默认值和 `extra="forbid"` 设计请求体字段是合理方式。新增 `article_style` 应复用现有 `ArticleRunCreate` 的写法，让 FastAPI 自动生成 OpenAPI schema，并由 Pydantic 做非法枚举校验。

## 4. 总体设计

### 4.1 核心决策

首期采用“单选文章风格 + 默认智能风格 + 可选语气覆盖”的方案。

原因：

- 与当前创建任务、配额扣减、并发限制和文章版本模型最兼容。
- 用户心智清晰：一个任务生成一篇文章。
- 工程风险可控：只需扩展请求字段、风格解析、prompt 注入、质量门和前端控件。
- 后续可以自然升级为多风格多版本：多个风格本质上是多个单风格任务或多个版本，不需要推翻首期设计。

### 4.2 总体流程

```mermaid
flowchart TD
    User["用户输入选题"] --> StyleSelect["选择文章风格<br/>未选择则 default"]
    StyleSelect --> API["POST /api/articles/runs"]
    API --> Validate["ArticleRunCreate 校验"]
    Validate --> ResolveStyle["ArticleStyleResolver<br/>解析 style_profile"]
    ResolveStyle --> PersistRun["保存 ArticleRun.input_json<br/>含 style_profile_snapshot"]
    PersistRun --> Queue["派发创作任务"]
    Queue --> Runner["ArticleCreationRunner"]
    Runner --> Brief["EditorialPlanner<br/>构建带风格的 EditorialBrief"]
    Brief --> Title["标题生成 Agent"]
    Title --> Outline["大纲生成 Agent"]
    Outline --> Body["正文创作 Agent"]
    Body --> AssetPlan["配图分析 Agent"]
    AssetPlan --> Assets["配图生成 Agent"]
    Assets --> Version["ArticleVersion<br/>保存 style 快照与最终内容"]
```

### 4.3 风格事实源

风格事实源分三层：

| 层级 | 字段 | 职责 |
| --- | --- | --- |
| 用户输入 | `article_style` | 用户选择的风格 ID，默认 `default`。 |
| 运行快照 | `style_profile_snapshot` | 后端解析后的完整风格规则，保存到 `ArticleRun.input_json`。 |
| 版本归档 | `content_json.editorial_style` | 最终文章版本使用的风格信息，便于编辑器展示和历史复现。 |

系统不得只保存 `article_style`。原因是风格预设未来会调整，如果历史任务只保存 ID，就无法解释当时为什么生成了某种标题、结构或正文。

## 5. 文章风格预设

### 5.1 风格枚举

首期提供 7 个风格：

```python
ArticleStylePreset = Literal[
    "default",
    "practical_guide",
    "deep_analysis",
    "story_insight",
    "opinion_column",
    "case_review",
    "light_social",
]
```

### 5.2 风格总览

| 风格 ID | 前端名称 | 适合选题 | 文章特征 |
| --- | --- | --- | --- |
| `default` | 默认智能风格 | 用户不确定风格时 | 系统根据选题自动平衡专业性、可读性和行动建议。 |
| `practical_guide` | 实用方法型 | 工具、效率、运营、写作、学习方法 | 标题强调问题和方法，正文必须包含步骤、清单、示例和行动建议。 |
| `deep_analysis` | 深度分析型 | 行业趋势、技术判断、商业模式、产品分析 | 结构强调背景、机制、影响、边界和判断依据，语气克制可信。 |
| `story_insight` | 故事洞察型 | 个人成长、经验复盘、职场、创作者经历 | 开篇用场景或故事，正文先共鸣再抽象洞察，结尾要有回扣和感悟。 |
| `opinion_column` | 观点评论型 | 热点评论、认知差、反常识观点 | 观点鲜明，有冲突和判断，但必须避免无依据攻击和过度绝对化。 |
| `case_review` | 案例复盘型 | 产品案例、创业复盘、营销案例、项目总结 | 按背景、动作、结果、教训、可复用清单展开。 |
| `light_social` | 轻松口语型 | 生活方式、泛知识、社媒传播、轻内容 | 短段落、口语化、互动感强，允许轻幽默但不强行玩梗。 |

### 5.3 `default`：默认智能风格

适合用户不选择风格时使用。

风格规则：

- 标题：优先生成痛点行动型、观点型和方法型标题，从中选择最稳妥的一条。
- 大纲：默认采用“痛点 -> 洞察 -> 方法 -> 示例 -> 行动”结构。
- 正文：专业但易懂，段落短小，有具体例子，避免报告腔。
- 配图：优先选择能解释文章结构或强化读者代入的图片。
- 质量门：沿用当前 Editorial Intelligence Layer 的通用规则。

适合示例：

```text
选题：AI 如何改变个人知识管理
标题方向：AI 如何重塑个人知识管理：从信息收藏到行动闭环
```

### 5.4 `practical_guide`：实用方法型

适合“读者看完就要照做”的文章。

风格规则：

- 标题必须出现问题、方法、步骤、清单、路径或行动承诺之一。
- 大纲必须包含至少一个步骤型章节。
- 正文每个主要章节都要包含可执行动作。
- 禁止只讲趋势、理念和抽象概念。
- 结尾必须给出轻量行动清单。

推荐结构：

```text
1. 先说读者当前卡住的问题
2. 提炼一个核心原则
3. 给出 3-5 个可执行步骤
4. 用一个具体场景演示
5. 给出今日可执行清单
```

配图倾向：

- 流程图。
- 步骤图。
- 清单图。
- 工作流截图感图片。

质量门加严项：

- `method_missing` 必须阻断。
- `example_missing` 必须阻断。
- 正文没有步骤词时降分。

### 5.5 `deep_analysis`：深度分析型

适合需要建立可信判断的文章。

风格规则：

- 标题克制，避免“震惊”“必然”“彻底改变”等夸张词。
- 大纲必须包含背景、机制、影响、边界。
- 正文要区分事实、推断和观点。
- 涉及数字、政策、市场规模、日期、法规、医学、法律、金融时必须降调或要求来源。
- 结尾应给出审慎判断，而不是煽动性号召。

推荐结构：

```text
1. 现象是什么
2. 背后的机制是什么
3. 它影响哪些角色
4. 它的限制和风险是什么
5. 我们应该如何判断下一步
```

配图倾向：

- 结构图。
- 对比图。
- Mermaid 流程图。
- 信息图或概念图。

质量门加严项：

- 高风险事实必须进入 `ClaimLedger`。
- `clickbait_risk` 必须阻断。
- 无来源具体数字必须删除、降调或要求人工确认。

### 5.6 `story_insight`：故事洞察型

适合更有人味和共鸣感的文章。

风格规则：

- 标题可以包含具体场景、经历或转折。
- 开篇必须使用日常场景、个人观察或类故事入口。
- 正文先让读者代入，再提炼观点和方法。
- 段落要自然，避免全篇像教程。
- 结尾回扣开篇场景，并提出互动问题。

推荐结构：

```text
1. 一个具体场景
2. 场景背后的真实困扰
3. 我从中看到的关键变化
4. 可以复用的方法或提醒
5. 回到读者自己的处境
```

配图倾向：

- 日常场景图。
- 情绪共鸣图。
- 人物工作状态图。
- 轻量概念图。

质量门加严项：

- `generic_opening` 必须阻断。
- 没有具体场景时降分。
- 结尾缺少回扣或互动时降分。

### 5.7 `opinion_column`：观点评论型

适合需要表达鲜明判断的文章。

风格规则：

- 标题可以更有冲突感，但不能标题党。
- 开篇要快速亮出问题或判断。
- 正文必须说明“为什么这样判断”。
- 至少包含一个边界说明或反方视角。
- 禁止攻击具体个人、群体或未核实对象。

推荐结构：

```text
1. 亮出争议或判断
2. 解释多数人忽略了什么
3. 给出核心论据
4. 承认边界或反方观点
5. 落到读者可以采取的态度或行动
```

配图倾向：

- 对比图。
- 观点结构图。
- 情绪较强但不夸张的场景图。

质量门加严项：

- 绝对化表达降分。
- 未给出边界说明时降分。
- 高风险指控必须删除或改写。

### 5.8 `case_review`：案例复盘型

适合讲清楚一个项目、产品、活动或组织实践。

风格规则：

- 标题应体现案例对象、动作、结果或教训。
- 大纲必须包含背景、做法、结果、复盘和可复用经验。
- 正文要区分“发生了什么”和“我们能学到什么”。
- 如果案例事实不足，应明确使用“假设性复盘”或“方法论拆解”，避免伪造事实。

推荐结构：

```text
1. 案例背景
2. 关键动作
3. 结果和反馈
4. 成败原因
5. 可复用清单
```

配图倾向：

- 时间线图。
- 复盘结构图。
- 产品/场景图。
- 表格化总结图。

质量门加严项：

- 案例事实不足时不得编造具体数据。
- 必须给出可复用经验。
- 结果描述缺少边界时降分。

### 5.9 `light_social`：轻松口语型

适合轻阅读、社媒传播和泛知识内容。

风格规则：

- 标题自然、轻快、有传播感。
- 正文短段落，口语化，但不低幼。
- 可以使用轻幽默和自嘲，但不要强行玩梗。
- 每节都要让读者容易扫读。
- 结尾适合提问、评论或收藏引导。

推荐结构：

```text
1. 一个轻松切入
2. 说清楚问题为什么常见
3. 给出简单判断
4. 提供几个小建议
5. 用互动问题收尾
```

配图倾向：

- 轻松场景图。
- 简单图标卡片。
- 会员允许且上下文适合时，可考虑表情包或动图。

质量门加严项：

- 强行玩梗降分。
- 段落过长降分。
- 缺少实际价值降分。

## 6. 数据结构设计

### 6.1 请求模型

在 `ArticleRunCreate` 中新增字段：

```python
ArticleStylePreset = Literal[
    "default",
    "practical_guide",
    "deep_analysis",
    "story_insight",
    "opinion_column",
    "case_review",
    "light_social",
]

class ArticleRunCreate(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    audience: str | None = Field(default=None, max_length=120)
    tone: str | None = Field(default=None, max_length=80)
    article_style: ArticleStylePreset = "default"
    target_platform: str = Field(default="wechat_longform", max_length=64)
    expected_length: int = Field(default=3000, ge=500, le=10000)
    visual_preference: list[VisualStrategy] = Field(default_factory=list, max_length=16)
    hitl_mode: HitlMode = "auto"
    asset_plan_review: bool = False

    model_config = ConfigDict(extra="forbid")
```

兼容性：

- 旧前端不传 `article_style` 时，默认 `default`。
- 非法风格由 FastAPI/Pydantic 返回 `422`。
- 由于 `extra="forbid"` 已存在，不能传入未定义的自定义风格字段。

### 6.2 风格 Profile

新增内部结构 `ArticleStyleProfile`。该结构可以使用 Pydantic `BaseModel` 或 frozen dataclass。建议使用 Pydantic，便于序列化和测试。

```python
class ToneProfile(BaseModel):
    voice: str
    rhythm: str
    paragraph_style: str
    avoid: list[str] = Field(default_factory=list)


class TitleStyleRules(BaseModel):
    required_signals: list[str] = Field(default_factory=list)
    allowed_patterns: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)
    clickbait_tolerance: Literal["low", "medium"] = "low"


class OutlineStyleRules(BaseModel):
    preferred_structure: list[str]
    required_sections: list[str] = Field(default_factory=list)
    pacing: str
    example_requirement: str


class BodyStyleRules(BaseModel):
    opening_rule: str
    section_rule: str
    evidence_rule: str
    action_rule: str
    closing_rule: str
    max_paragraph_chars: int


class VisualStyleRules(BaseModel):
    preferred_visual_roles: list[str] = Field(default_factory=list)
    preferred_visual_types: list[str] = Field(default_factory=list)
    avoid_visual_types: list[str] = Field(default_factory=list)
    caption_strategy: str


class QualityStyleRules(BaseModel):
    blocking_issue_codes: list[str] = Field(default_factory=list)
    weighted_dimensions: dict[str, int] = Field(default_factory=dict)
    repair_hints: list[str] = Field(default_factory=list)


class ArticleStyleProfile(BaseModel):
    id: ArticleStylePreset
    version: str
    label: str
    description: str
    use_cases: list[str]
    tone_profile: ToneProfile
    title_rules: TitleStyleRules
    outline_rules: OutlineStyleRules
    body_rules: BodyStyleRules
    visual_rules: VisualStyleRules
    quality_rules: QualityStyleRules
```

### 6.3 运行快照

创建任务时，`ArticleRun.input_json` 应包含：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "audience": "中文自媒体读者",
  "tone": "专业但易懂",
  "article_style": "practical_guide",
  "style_source": "user_selected",
  "style_profile_snapshot": {
    "id": "practical_guide",
    "version": "style_v1",
    "label": "实用方法型",
    "description": "适合需要让读者看完就能行动的文章",
    "tone_profile": {
      "voice": "清晰、直接、可信",
      "rhythm": "先问题后步骤",
      "paragraph_style": "短段落，步骤清晰",
      "avoid": ["空泛趋势", "无行动建议"]
    }
  }
}
```

`style_source` 取值建议：

- `default`：用户未主动选择，系统使用默认风格。
- `user_selected`：用户主动选择。
- `legacy_default`：历史任务没有风格字段，读取时使用兼容默认。

### 6.4 文章版本归档

创建 `ArticleVersion` 时，在 `content_json` 中增加：

```json
{
  "editorial_style": {
    "id": "practical_guide",
    "version": "style_v1",
    "label": "实用方法型",
    "source": "user_selected"
  }
}
```

用途：

- 编辑器可展示当前文章风格。
- 后续 AI 编辑助手可根据原风格继续改写。
- 多风格版本对比时可以按风格筛选。

## 7. 后端实现设计

### 7.1 新增模块

建议新增：

```text
backend/app/services/editorial/style_presets.py
backend/tests/test_article_style_presets.py
```

`style_presets.py` 职责：

- 定义 `ArticleStylePreset` 允许值。
- 定义 `ArticleStyleProfile` 相关结构。
- 提供内置风格注册表 `STYLE_PRESETS`。
- 提供 `ArticleStyleResolver`。
- 合并用户 `tone` 覆盖。
- 输出可序列化快照。

核心接口：

```python
class ArticleStyleResolver:
    def resolve(self, *, article_style: str | None, tone: str | None) -> ResolvedArticleStyle:
        ...


class ResolvedArticleStyle(BaseModel):
    source: Literal["default", "user_selected", "legacy_default"]
    profile: ArticleStyleProfile
    prompt_instruction: str
```

### 7.2 创建任务接入

在 `ArticleRunService.create_run()` 中：

1. 接收 `payload.article_style`。
2. 调用 `ArticleStyleResolver.resolve()`。
3. 将 `article_style`、`style_source`、`style_profile_snapshot` 写入 `input_json`。
4. 写入 `editorial.style.resolved` 事件。

建议事件：

```json
{
  "event": "editorial.style.resolved",
  "data": {
    "run_id": "run_123",
    "article_style": "practical_guide",
    "style_label": "实用方法型",
    "style_version": "style_v1",
    "style_source": "user_selected"
  }
}
```

事件价值：

- 前端工作台可以展示本次文章风格。
- 排查 prompt 质量时可以快速知道风格分支。
- 多风格能力上线后可复用事件结构。

### 7.3 EditorialBrief 接入

当前 `EditorialPlanner.build_brief()` 会读取 `payload` 生成 `EditorialBrief`。建议扩展 `EditorialBrief`：

```python
class EditorialBrief(BaseModel):
    topic: str
    audience: str
    tone: str
    target_platform: str
    expected_length: int
    article_style: str = "default"
    style_label: str = "默认智能风格"
    style_version: str = "style_v1"
    reader_pain_points: list[str] = Field(default_factory=list)
    reader_motivations: list[str] = Field(default_factory=list)
    content_promise: str
    authenticity_guidelines: list[str] = Field(default_factory=list)
    style_guidelines: list[str] = Field(default_factory=list)
```

`style_guidelines` 从 `style_profile_snapshot` 转换得到，给质量门和 prompt 使用。

兼容策略：

- 历史任务没有 `style_profile_snapshot` 时，按 `default` 解析。
- 测试中直接构造 `EditorialBrief` 时，字段提供默认值，减少旧测试改动。

### 7.4 标题生成 Agent 接入

当前 `_generate_title()` prompt 只包含选题、读者和语气。应增加风格指令：

```text
文章风格：实用方法型
风格目标：让读者看完后能照做
标题要求：
- 至少 1 个标题体现具体问题
- 至少 1 个标题体现方法或步骤
- 避免空泛趋势判断
- 不要使用无法兑现的承诺
```

对 `TitleResult.candidates[].style` 的要求：

- 不再只返回“观点型”“行动型”这类宽泛标签。
- 应结合文章风格，例如“实用步骤型”“痛点方法型”“案例复盘型”“故事转折型”。

质量门：

- `TitleQualityGate` 根据 `brief.article_style` 调整规则。
- `deep_analysis` 对标题党零容忍。
- `practical_guide` 要求标题含方法或行动承诺。
- `story_insight` 要求标题具备场景或情绪钩子。

### 7.5 大纲生成 Agent 接入

当前 `_generate_outline()` prompt 只包含标题、选题、读者和期望字数。应增加风格结构模板。

示例：

```text
文章风格：案例复盘型
推荐结构：
1. 案例背景
2. 关键动作
3. 结果和反馈
4. 成败原因
5. 可复用清单
每个章节都需要说明它在复盘中的作用。
```

对 `OutlineSection` 的影响：

- `title` 应符合风格结构。
- `goal` 应说明章节职责。
- `key_points` 应体现风格的必要元素。
- `visual_hint` 应与风格配图角色一致。

质量门：

- `OutlineQualityGate` 增加 style-aware 检查。
- `practical_guide` 缺少步骤章节时失败。
- `case_review` 缺少复盘/教训章节时失败。
- `deep_analysis` 缺少边界/风险章节时降分。

### 7.6 正文创作 Agent 接入

当前 `_generate_body()` 对每个章节流式生成 Markdown，只传入标题、选题、读者、语气、章节目标和关键点。应增加：

- 风格名称。
- 开篇规则。
- 段落规则。
- 例子要求。
- 证据边界。
- 结尾规则。
- 禁用表达。

示例：

```text
文章风格：故事洞察型
正文规则：
- 先写读者熟悉的具体场景，再提炼观点
- 每节至少包含一个具体细节
- 避免报告腔和口号
- 段落尽量短，适合移动端阅读
- 结尾回扣开篇场景，并提出一个互动问题
```

正文质量门：

- `BodyQualityGate` 根据风格调整阻断项。
- `light_social` 对段落长度更敏感。
- `story_insight` 对 `generic_opening` 零容忍。
- `deep_analysis` 对事实风险更敏感。

### 7.7 配图分析 Agent 接入

文章风格也会影响配图：

- `practical_guide`：优先流程图、步骤图、清单图。
- `deep_analysis`：优先结构图、对比图、信息图、Mermaid。
- `story_insight`：优先真实场景图和情绪图。
- `opinion_column`：优先对比图和观点结构图。
- `case_review`：优先时间线、复盘框架、案例场景图。
- `light_social`：优先轻松场景图、图标卡片；在上下文适合且权益允许时可用 meme/giphy。

实现方式：

- 在 `_plan_assets()` prompt 中加入 `style_profile.visual_rules`。
- 在 fallback visual slot 生成时读取风格规则。
- 写入 `VisualSlotPlan.style_preset`。
- 写入 `intent_tags`，例如 `method_steps`、`deep_structure`、`daily_scene`、`case_timeline`。

### 7.8 最终文章版本接入

`_create_version()` 调用时应把风格信息写入 `content_json`：

```python
content_json={
    **composed.content_json,
    "assets": asset_results,
    "markdown": composed.content_markdown,
    "editorial_quality": final_editorial_report.model_dump(),
    "editorial_style": _style_summary_from_run(run),
}
```

后续编辑器、AI 编辑助手和多版本比较都以 `ArticleVersion.content_json.editorial_style` 为准。

## 8. API 设计

### 8.1 创建任务接口

接口：

```http
POST /api/articles/runs
```

新增请求字段：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `article_style` | enum | 否 | `default` | 文章风格预设。 |

允许值：

```ts
type ArticleStylePreset =
  | 'default'
  | 'practical_guide'
  | 'deep_analysis'
  | 'story_insight'
  | 'opinion_column'
  | 'case_review'
  | 'light_social'
```

请求示例：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "audience": "中文自媒体读者",
  "article_style": "practical_guide",
  "tone": null,
  "target_platform": "wechat_longform",
  "expected_length": 3000,
  "visual_preference": ["pexels", "mermaid", "iconify", "svg"],
  "hitl_mode": "auto",
  "asset_plan_review": false
}
```

响应结构不变：

```json
{
  "run_id": "run_123",
  "article_id": "article_123",
  "status": "created",
  "events_url": "/api/articles/runs/run_123/events"
}
```

### 8.2 任务详情接口

`GET /api/articles/runs/{run_id}` 的 `input` 字段会自然包含：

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

不需要新增顶层响应字段，避免破坏现有结构。但前端可以从 `input.article_style` 读取展示。

### 8.3 SSE 事件

新增事件：

```text
editorial.style.resolved
```

事件数据：

```json
{
  "run_id": "run_123",
  "article_style": "practical_guide",
  "style_label": "实用方法型",
  "style_version": "style_v1",
  "style_source": "user_selected"
}
```

前端处理建议：

- 工作台顶部展示风格名称。
- Agent 时间线中不必新增第 6 个 Agent，只作为创作参数事件展示。
- 事件流断线重连时，该事件可从历史事件回放恢复。

### 8.4 错误响应

非法风格：

```json
{
  "detail": [
    {
      "type": "literal_error",
      "loc": ["body", "article_style"],
      "msg": "Input should be ...",
      "input": "unknown_style"
    }
  ]
}
```

该错误由 FastAPI/Pydantic 返回 `422`。项目若后续希望统一业务错误格式，可在全局 validation handler 中归一化，但首期不强制。

## 9. 前端设计

### 9.1 类型扩展

在 `frontend/src/types/articleRuns.ts` 新增：

```ts
export type ArticleStylePreset =
  | 'default'
  | 'practical_guide'
  | 'deep_analysis'
  | 'story_insight'
  | 'opinion_column'
  | 'case_review'
  | 'light_social'

export interface ArticleRunCreateRequest {
  topic: string
  audience?: string | null
  tone?: string | null
  article_style?: ArticleStylePreset
  target_platform?: string
  expected_length?: number
  visual_preference?: VisualStrategy[]
  hitl_mode?: HitlMode
  asset_plan_review?: boolean
}
```

### 9.2 风格选项配置

建议新增：

```text
frontend/src/config/articleStyles.ts
```

示例：

```ts
export const articleStyleOptions = [
  {
    value: 'default',
    label: '默认智能风格',
    description: '自动平衡专业性、可读性和行动建议。',
  },
  {
    value: 'practical_guide',
    label: '实用方法型',
    description: '适合教程、工具、效率和运营方法。',
  },
]
```

### 9.3 新建页交互

建议在“语气”之前增加“文章风格”区域。

交互要求：

- 默认选中 `default`。
- 风格为单选，不做多选。
- 每个选项显示名称和一句简短说明。
- `tone` 字段保留，但可以改为“自定义语气补充”，让用户知道它是可选覆盖项。
- 提交时把 `article_style` 放入 payload。

不建议首期使用复杂弹窗或风格向导。风格选择是任务参数，应直接出现在新建任务表单中。

### 9.4 工作台与编辑器展示

工作台：

- 页面 header 可展示风格标签，例如“实用方法型”。
- 收到 `editorial.style.resolved` 事件后更新展示。

编辑器：

- 从文章版本 `content_json.editorial_style` 展示文章风格。
- 若历史文章缺少该字段，显示“默认智能风格”或不显示。

## 10. 多风格多版本扩展设计

### 10.1 为什么不在首期实现

一次选择多个风格生成多篇文章会引入以下复杂度：

- 额度扣减：生成 3 个风格是扣 1 次还是 3 次。
- 并发限制：多个风格是并行跑还是串行跑。
- 任务归属：一个 `ArticleRun` 管多个风格，还是多个 `ArticleRun`。
- 版本归属：多个结果是多个 `Article`，还是同一 `Article` 的多个 `ArticleVersion`。
- 前端体验：用户需要对比标题、结构、正文和素材，工作台复杂度明显上升。
- 失败处理：某个风格失败时是否影响其他风格。

因此，首期不做多选，先把单风格能力做稳定。

### 10.2 二期推荐模型

二期建议实现“多风格变体任务”：

```text
StyleVariantBatch
-> parent_article_id
-> variant_runs[]
```

每个风格仍创建独立 `ArticleRun`，共享同一个 `topic`、`audience` 和基础参数，但 `article_style` 不同。

优点：

- 复用现有任务状态机。
- 复用现有 SSE 事件。
- 每个风格独立失败、独立重试。
- 额度扣减可按 run 计算。
- 后续可以把多个 run 的结果合并为同一文章的多个版本。

二期 API 可设计为：

```http
POST /api/articles/style-variants
```

请求：

```json
{
  "topic": "AI 如何改变个人知识管理",
  "article_styles": ["practical_guide", "deep_analysis", "story_insight"],
  "audience": "中文自媒体读者",
  "target_platform": "wechat_longform",
  "expected_length": 3000
}
```

响应：

```json
{
  "batch_id": "style_batch_123",
  "runs": [
    {
      "run_id": "run_1",
      "article_style": "practical_guide",
      "events_url": "/api/articles/runs/run_1/events"
    }
  ]
}
```

该扩展不影响首期 `article_style` 字段设计。

## 11. 权限、会员与额度

### 11.1 首期规则

- 文章风格选择不额外收费。
- 每次创建任务仍按现有逻辑扣减 1 次 `article_generation`。
- 风格不会绕过 `visual_preference` provider 权益检查。
- 即使 `light_social` 风格倾向表情包，也必须经过现有 `ensure_visual_preferences_allowed()`。

### 11.2 二期多风格规则建议

二期多风格批量生成建议：

- 选择 N 个风格，扣减 N 次 `article_generation`。
- 免费用户可限制最多选择 2 个风格。
- VIP 用户可选择更多风格，但仍受 `vip_max_concurrent_runs` 保护。
- 管理员继续沿用现有 admin bypass。

## 12. 兼容性与迁移

### 12.1 后向兼容

旧请求不传 `article_style`：

- Pydantic 默认填充 `default`。
- 后端解析出默认风格。
- 当前用户体验不受影响。

历史任务没有 `style_profile_snapshot`：

- 读取时视作 `legacy_default`。
- 不修改历史数据。
- 编辑器可显示“默认智能风格”或不显示风格。

### 12.2 不需要数据库迁移

首期不新增数据库列：

- `ArticleRun.input_json` 保存运行输入和风格快照。
- `ArticleRun.state_json` 保存运行中的 editorial brief 和质量报告。
- `ArticleVersion.content_json` 保存最终风格摘要。

未来如果需要按风格筛选文章库，再考虑给 `articles` 或 `article_versions` 增加 `article_style` 索引列。

## 13. Prompt 与质量门版本管理

### 13.1 风格版本

所有内置风格使用版本号：

```text
style_v1
```

风格规则变化时：

- 小幅文案调整可以继续使用 `style_v1`。
- 结构、质量门或输出规则发生明显变化时升级到 `style_v2`。
- 每次运行保存实际版本。

### 13.2 Prompt 审计

当前系统已经有 `agent_audit`、prompt hash 和 schema version。风格接入后，agent audit 中应增加：

```json
{
  "article_style": "practical_guide",
  "style_version": "style_v1"
}
```

用途：

- 排查某次生成质量问题。
- 比较不同风格对模型输出的影响。
- 评估风格版本升级是否带来回归。

## 14. 实施计划

### 14.1 第一阶段：基础风格链路

目标：用户可以选择风格，后端保存风格快照，生成链路能读取风格。

改动：

- 后端 `ArticleRunCreate` 新增 `article_style`。
- 新增 `style_presets.py` 和 `ArticleStyleResolver`。
- `ArticleRunService.create_run()` 保存 `style_profile_snapshot`。
- 新增 `editorial.style.resolved` 事件。
- 前端 `ArticleRunCreateRequest` 新增 `article_style`。
- 新建页新增文章风格单选。
- API 文档更新。

### 14.2 第二阶段：5 个智能体风格注入

目标：风格真正影响标题、大纲、正文和配图。

改动：

- `_generate_title()` 注入标题风格规则。
- `_generate_outline()` 注入结构模板。
- `_generate_body()` 注入正文写作规则。
- `_plan_assets()` 注入视觉风格规则。
- fallback title/outline/body/visual slot 也读取风格规则，避免无 API key 时测试不体现风格。
- `ArticleVersion.content_json` 保存 `editorial_style`。

### 14.3 第三阶段：风格质量门

目标：不同风格有不同质量验收标准。

改动：

- `TitleQualityGate` 增加 style-aware 检查。
- `OutlineQualityGate` 增加 style-aware 检查。
- `BodyQualityGate` 增加 style-aware 检查。
- `VisualNarrativeGate` 读取 `visual_rules`。
- `FinalEditorialQualityGate` 汇总风格维度评分。

### 14.4 第四阶段：浏览器验收与文档沉淀

目标：完成可见闭环。

改动：

- 回归后端测试。
- 回归前端测试。
- 运行构建。
- 浏览器验证默认风格和至少一个非默认风格。
- 更新 `docs/api/ai-core-creation-api.md`。
- 更新 `docs/status/ai-core-creation-implementation-status.md` 或新增风格功能状态文档。

### 14.5 第五阶段：多风格多版本预留实现

目标：在单风格稳定后，支持一次选择多个风格生成多个变体。

改动方向：

- 新增 style variant batch 模型或服务。
- 批量创建多个 `ArticleRun`。
- 批量 SSE 聚合或列表轮询。
- 文章库和编辑器支持风格版本对比。
- 按风格数量扣减额度。

## 15. 文件级改动清单

### 15.1 后端

| 文件 | 改动 |
| --- | --- |
| `backend/app/schemas/article_runs.py` | 新增 `ArticleStylePreset` 和 `ArticleRunCreate.article_style`。 |
| `backend/app/services/editorial/style_presets.py` | 新增风格注册表、profile schema 和 resolver。 |
| `backend/app/services/article_runs.py` | 创建任务时解析并保存风格快照，写入风格事件。 |
| `backend/app/services/editorial/planner.py` | `EditorialBrief` 构建时读取风格规则。 |
| `backend/app/ai/editorial_schemas.py` | 扩展 `EditorialBrief` 风格字段。 |
| `backend/app/workflows/article_creation/runner.py` | 标题、大纲、正文、配图 prompt 注入风格规则，版本写入风格摘要。 |
| `backend/app/services/editorial/quality.py` | 增加 style-aware 质量门。 |
| `backend/tests/test_article_style_presets.py` | 新增风格 resolver 和 profile 测试。 |
| `backend/tests/test_article_runs.py` | 补创建任务默认风格、指定风格、非法风格相关测试。 |
| `backend/tests/test_article_generation_workflow.py` | 补风格贯穿 runner 和版本落库测试。 |
| `backend/tests/test_editorial_intelligence.py` | 补不同风格质量门行为测试。 |

### 15.2 前端

| 文件 | 改动 |
| --- | --- |
| `frontend/src/types/articleRuns.ts` | 新增 `ArticleStylePreset` 和 `article_style` 字段。 |
| `frontend/src/config/articleStyles.ts` | 新增风格选项配置。 |
| `frontend/src/views/NewCreationView.vue` | 新增文章风格单选控件，提交 payload。 |
| `frontend/src/stores/articleRuns.ts` | 处理 `editorial.style.resolved` 事件并保存当前风格信息。 |
| `frontend/src/api/articleRuns.test.ts` | 补 API payload 测试。 |
| `frontend/src/stores/articleRuns.test.ts` | 补事件消费测试。 |

### 15.3 文档

| 文件 | 改动 |
| --- | --- |
| `docs/api/ai-core-creation-api.md` | 更新创建任务请求字段、TS 类型、错误响应和 SSE 事件。 |
| `docs/status/ai-core-creation-implementation-status.md` | 记录风格功能实现范围、验证命令和已知限制。 |

## 16. 测试与验收设计

### 16.1 后端单元测试

必须覆盖：

- `ArticleRunCreate` 未传 `article_style` 时默认为 `default`。
- 指定 `practical_guide` 等合法风格时通过校验。
- 非法风格返回 `422`。
- `ArticleStyleResolver` 能输出完整 `style_profile_snapshot`。
- `tone` 覆盖不会破坏风格核心规则。
- 历史任务缺少风格快照时 fallback 到 `legacy_default`。

### 16.2 后端工作流测试

必须覆盖：

- 创建任务后 `input_json.article_style` 和 `style_profile_snapshot` 已保存。
- 写入 `editorial.style.resolved` 事件。
- `EditorialBrief` 包含风格字段。
- 标题、大纲、正文、配图 prompt 或 fallback 输出能体现所选风格。
- 最终 `ArticleVersion.content_json.editorial_style` 已保存。

### 16.3 前端测试

必须覆盖：

- 新建页默认选中 `default`。
- 选择风格后 payload 包含 `article_style`。
- API client 测试包含新字段。
- 工作台能消费 `editorial.style.resolved` 事件。

### 16.4 浏览器验收

至少验证两条路径：

1. 默认风格：
   - 打开新建页，不改文章风格。
   - 提交选题。
   - 任务完成。
   - 工作台显示默认风格。
   - 编辑器能读取生成文章。

2. 非默认风格：
   - 选择 `practical_guide` 或 `story_insight`。
   - 提交同一个或相近选题。
   - 标题、大纲和正文表现出对应风格。
   - 编辑器版本 metadata 保存风格。

如条件允许，可对同一选题分别生成 `practical_guide` 和 `deep_analysis`，人工检查标题、结构和正文节奏差异。

### 16.5 验证命令

实现完成后建议执行：

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m pytest
```

```bash
cd frontend
npm run test:unit
npm run build
```

如果涉及真实浏览器联调，按项目现有方式启动后端和前端，使用浏览器验证创建任务到编辑器查看的完整链路。

## 17. 风险与应对

### 17.1 风格只影响标签，不影响内容

风险：前端传了风格，但模型输出仍然同质化。

应对：

- 风格必须拆为标题、大纲、正文、配图和质量门规则。
- fallback 也必须体现风格，避免测试环境假通过。
- 浏览器验收必须对比至少两个风格。

### 17.2 prompt 变长导致成本和不稳定增加

风险：每个阶段都注入完整 profile，prompt 过长。

应对：

- resolver 生成短版 `prompt_instruction`。
- 每个 Agent 只注入自己需要的规则。
- 完整 `style_profile_snapshot` 存数据库，prompt 使用压缩版。

### 17.3 风格与用户 tone 冲突

风险：用户选择 `deep_analysis`，但 `tone` 写“非常搞笑夸张”。

应对：

- `tone` 作为轻量覆盖，不允许覆盖风格的安全边界。
- resolver 合并时保留风格禁用表达和质量门。
- 风格冲突不报错，优先保证内容安全和质量。

### 17.4 多风格能力过早复杂化

风险：一次实现多选风格导致额度、并发、版本对比和失败处理复杂度上升。

应对：

- 首期只实现单选。
- 文档预留二期模型。
- 单风格能力稳定后再做批量变体。

### 17.5 历史任务兼容问题

风险：旧任务没有风格字段，前端或后端读取报错。

应对：

- 所有读取逻辑都通过 helper 获取风格。
- 缺失时返回 `legacy_default`。
- 前端展示时允许风格为空。

## 18. 完成定义

本功能进入 `Ready for Human QA` 的条件：

- 设计状态已由用户确认，或用户明确要求按当前方案实现。
- 后端 `ArticleRunCreate` 支持 `article_style`，默认 `default`。
- 后端保存 `style_profile_snapshot`。
- 5 个智能体中的标题、大纲、正文、配图分析阶段都读取风格规则。
- 最终 `ArticleVersion.content_json` 保存风格摘要。
- 前端新建页支持风格选择。
- 默认风格和至少一个非默认风格完成端到端生成。
- API 文档已同步更新。
- 状态文档已同步更新。
- 后端测试、前端测试和构建通过。
- 浏览器验证完成，并记录验证结果。
- 未自动执行 `git commit`、`git push`、PR 或部署。

进入 `Accepted` 还需要用户完成人工测试并确认通过。

## 19. 后续迭代记录

后续可在本文档继续追加：

- `style_v2` 风格规则调整记录。
- 多风格批量生成设计和实现状态。
- 不同风格的 eval 数据集和质量评分变化。
- 用户选择风格的使用数据和默认排序调整依据。
