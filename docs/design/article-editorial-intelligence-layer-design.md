# 文章 Editorial Intelligence Layer 设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章标题、开篇、大纲、正文、配图、结尾、事实可信度、读者体验和质量评估增强
- 创建日期：2026-05-22
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-22 | Review | 创建文章 Editorial Intelligence Layer 正式设计方案，覆盖现有 5 个智能体质量增强、读者体验优化、图片精准度、事实可信度、结构化输出、质量门、评估体系和分阶段实施计划。 |
| v0.2 | 2026-05-22 | Approved | 根据当前方案完成首批工程落地：新增 editorial schema、质量门、ClaimLedger、VisualNarrativeGate、VisionQualityGate、SSE 事件、前端内容质量面板、素材 vision metadata 和 eval runner 骨架。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经完成 AI 图文创作核心链路：用户提交选题后，系统通过 5 个智能体串行完成标题生成、大纲生成、正文创作、配图分析和配图生成。后端已经具备 `ArticleCreationRunner`、`AIClient`、Pydantic 结构化 schema、SSE 事件、HITL 标题/大纲确认、`VisualAssetOrchestrator` 多来源图片编排、provider fallback、候选评分、质量门和正文段落锚点插图能力。

现有系统解决了“能生成一篇文章”的问题，但要生成更优秀的文章，还需要进一步解决以下问题：

- 标题是否真正击中读者痛点，而不是泛泛陈述主题。
- 开篇是否能通过日常经历拉近距离，而不是以空泛背景句开头。
- 正文是否有真情、观点、实例和行动建议，而不是堆叠抽象概念。
- 语气是否自然亲切，段落是否短小易读，是否适合移动端扫读。
- 文章是否有叙事节奏和层次，而不是平铺直叙。
- 结尾是否能形成感悟、共鸣和互动，而不是机械总结。
- 图片是否有叙事价值和信息价值，而不是只满足“有图”。
- 事实性内容是否可信，是否避免无来源的绝对化判断。
- 每次模型、prompt 或 provider 调整后，文章质量是否能被稳定评估。

因此，本方案提出在现有 5 个智能体外增加一层内部的 `Editorial Intelligence Layer`。该层不作为用户可见的第 6 个智能体，而是贯穿 5 个智能体的结构化策划、质量门、修复循环和评估体系。

### 1.2 核心目标

- 让标题生成从“相关标题”升级为“痛点、悬念、承诺、真实边界兼具的点击标题”。
- 让大纲从“章节列表”升级为“读者体验与叙事节奏蓝图”。
- 让正文从“按点写作”升级为“场景、观点、实例、方法、感悟完整的自然中文长文”。
- 让配图从“段落相关”升级为“承担场景、对比、证据、结构、情绪或互动功能的叙事图片”。
- 让最终文章通过可解释质量门控制可读性、事实可信度、图片精准度和读者体验。
- 建立 eval 数据集和质量指标，使 prompt、模型、schema、provider 调整可回归验证。

### 1.3 非目标

本方案不在首期实现以下能力：

- 不把用户可见的 5 个智能体扩展为 6 个或更多智能体。
- 不立即全量迁移到 LangGraph；首期继续沿用现有 `ArticleCreationRunner`。
- 不实现完整 SEO 竞品分析、热点选题系统或全网资料检索平台。
- 不实现公众号、WordPress、Medium 等渠道发布。
- 不实现自动 A/B 投放、真实点击率统计或外部数据归因。
- 不让 AI 自动生成无来源的事实、数据、政策、价格、医学、法律、金融结论。

## 2. 当前项目事实

### 2.1 已有创作主链路

当前主链路为：

```text
ArticleRunService
-> ArticleCreationRunner
-> AIClient
-> title_agent
-> outline_agent
-> body_agent
-> asset_analysis_agent
-> VisualAssetOrchestrator / asset_generation_agent
-> ArticleComposer
-> ArticleVersion
```

其中：

- 标题、大纲和配图分析使用结构化 JSON 输出，并通过 Pydantic schema 校验。
- 正文使用流式 Markdown 输出，并通过 `body.delta` 事件推送。
- 配图分析会基于正文语义段落生成 `VisualAssetPlan`。
- 图片生成阶段已支持多 provider、fallback chain、候选评分、质量门、存储和正文锚点插入。
- `ArticleComposer` 会校验段落锚点，避免图片插入错误位置。
- `run.state_json` 已承载标题结果、大纲结果、正文、语义段落、配图计划和素材结果，适合作为新增 editorial 状态的落点。

### 2.2 已有质量控制能力

当前已具备以下质量控制基础：

- `_complete_schema_json()` 对结构化模型输出做 Pydantic 校验、语义修复重试和 fallback。
- `VisualAssetOrchestrator` 根据 provider 决策链逐个尝试候选。
- `AssetSelector` 对图片候选做语义、视觉质量、位置适配、来源可靠性和重复惩罚评分。
- `VisualQualityGate` 对最终候选做核心实体、禁止元素、授权、安全标签和重复来源检查。
- `ArticleComposer` 根据 `target_block_id` 和 `anchor_hash` 插入图片，锚点不匹配时跳过并记录 warning。

### 2.3 当前缺口

当前系统仍有以下缺口：

- 标题缺少痛点、悬念、读者承诺、标题党风险和事实夸大风险的结构化评估。
- 大纲缺少叙事节奏、情绪节拍、实例要求、事实要求和读者收获字段。
- 正文缺少开篇、结尾、段落长度、抽象词密度、实例密度、观点密度和自然语气质量门。
- 事实性内容缺少 `ClaimLedger`，无法区分已验证事实、未验证事实和应降调表达。
- 图片质量门主要依赖 metadata，缺少 vision 模型对真实图片内容的二次确认。
- 图片缺少“叙事角色”字段，无法判断图片是否提升阅读体验。
- 缺少统一的文章质量 eval 数据集，模型或 prompt 改动后难以量化质量变化。
- prompt 目前集中在 runner 中，缺少版本化、hash、schema version 和运行审计。

## 3. 外部依据与设计原则

### 3.1 LangGraph 与工作流设计依据

Context7 查询的 LangGraph Python 文档显示，LangGraph 适合 long-running、stateful、human-in-the-loop、streaming 和 checkpoint 场景。文档中的 prompt chaining、routing、interrupt、Command resume 和 checkpointer 模式，与本项目的 5 个智能体、HITL、SSE 和长任务状态恢复高度匹配。

本方案采用的策略是：

- 首期不重写现有 runner，避免引入大范围迁移风险。
- 先将质量门、状态对象、修复策略和 eval 补齐。
- 后续当分支、恢复、人工审阅和节点重试复杂度进一步上升时，再将现有 runner 平滑迁移为 LangGraph nodes。

### 3.2 结构化输出依据

OpenAI Structured Outputs 文档说明，JSON mode 只能保证输出是有效 JSON，Structured Outputs 才能保证 schema adherence。DeepSeek JSON Output 文档也说明需要设置 `response_format={"type":"json_object"}`、prompt 中包含 JSON 示例、合理设置 `max_tokens`，并注意 JSON Output 可能偶发空 content。DeepSeek Function Calling strict mode 支持部分 JSON Schema 严格约束，但需要使用 beta base url，且 schema 支持范围有限。

因此本方案要求：

- 继续保留应用侧 Pydantic 校验，不信任任何模型原始输出。
- 对 OpenAI provider 优先使用 strict JSON Schema 或 SDK Pydantic parse。
- 对 DeepSeek provider 继续使用 JSON Output，并补示例、`max_tokens`、空 content 处理、`finish_reason` 检查和语义修复。
- 对适合工具调用的结构化节点，预留 DeepSeek strict function calling 适配层。

### 3.3 内容质量与读者体验依据

Google Search Central 强调 people-first content，即内容应服务真实读者，提供有用、可靠、令人满意的信息体验，而不是为了搜索引擎或流量制造内容。Nielsen Norman Group 眼动研究说明，用户经常扫读网页，标题、前几行、段首、小标题、列表、图片和 caption 对阅读体验非常关键；移动端不应使用纯装饰图片，图片只有在提供信息价值时才应出现。

因此本方案要求：

- 优先服务读者目标，而不是固定追求字数或堆砌关键词。
- 标题和开篇必须让读者迅速知道“这篇文章和我有什么关系”。
- 小标题和段首要能被扫读理解。
- 图片必须提供信息价值、情绪价值或结构解释价值。
- 内容必须避免无依据承诺和无法回答的问题。

### 3.4 Agent 复杂度原则

Anthropic Building Effective Agents 提醒，生产系统应优先使用简单、可组合、可调试的 workflow；复杂 agent 会带来成本和延迟，需要在有明确收益时引入。本项目的文章生成任务有明确阶段、明确输入输出和强业务状态机，首期继续采用 workflow 更合适。

因此本方案要求：

- 不为了“多智能体”而增加更多用户可见智能体。
- 将复杂度放在结构化契约、质量门、评估和修复策略中。
- 对每个阶段设置清晰输入、输出、错误和可观测事件。

## 4. 总体架构设计

### 4.1 核心概念

`Editorial Intelligence Layer` 是一组内部服务和数据契约，位于 `ArticleCreationRunner` 与 5 个智能体之间：

```text
用户输入
-> EditorialBriefBuilder
-> title_agent
-> TitleQualityGate
-> ReaderJourneyPlanner / outline_agent
-> OutlineQualityGate
-> body_agent
-> BodyQualityGate / ClaimLedgerBuilder
-> asset_analysis_agent
-> VisualNarrativeGate
-> asset_generation_agent / VisualAssetOrchestrator
-> VisionQualityGate
-> ArticleComposer
-> FinalEditorialQualityGate
-> ArticleVersion
```

该层包含 6 类核心能力：

- 读者意图规划：明确读者、痛点、动机、平台和阅读场景。
- 叙事节奏规划：明确开篇、痛点、观点、实例、方法、反思和互动。
- 内容质量控制：控制标题、开篇、正文、结尾和语气。
- 事实可信控制：识别事实声明，要求来源、降调或删除。
- 图片叙事控制：让图片承担阅读体验功能，而不是只做装饰。
- 评估与修复：对不合格阶段做局部修复，并沉淀 eval 指标。

### 4.2 推荐模块划分

| 模块 | 建议路径 | 职责 |
| --- | --- | --- |
| Editorial schema | `backend/app/ai/editorial_schemas.py` | 定义 `EditorialBrief`、`ReaderJourneyPlan`、`ClaimLedger`、`EditorialQualityReport` 等结构化对象。 |
| Prompt 模板 | `backend/app/ai/prompts/` | 管理标题、大纲、正文、配图、质量门、修复 prompt，并记录版本。 |
| Editorial planner | `backend/app/services/editorial/planner.py` | 从用户输入生成或补齐 `EditorialBrief` 和 `ReaderJourneyPlan`。 |
| Editorial gates | `backend/app/services/editorial/quality.py` | 标题、大纲、正文、结尾、全文质量门和修复建议。 |
| Claim ledger | `backend/app/services/editorial/claims.py` | 抽取事实声明、风险分级、来源要求和降调策略。 |
| Visual narrative gate | `backend/app/services/editorial/visuals.py` | 校验图片叙事角色、插图密度、泛图库风险和 caption 质量。 |
| Eval runner | `backend/app/services/editorial/evals.py` | 本地黄金集评估、模型回归、质量分记录。 |
| Runner 集成 | `backend/app/workflows/article_creation/runner.py` | 串联新增 editorial 阶段和现有 5 个智能体。 |

### 4.3 数据落点

首期不新增大量表，优先写入 `ArticleRun.state_json`：

```json
{
  "editorial_brief": {},
  "reader_journey_plan": {},
  "title_quality_report": {},
  "outline_quality_report": {},
  "body_quality_report": {},
  "claim_ledger": {},
  "visual_narrative_report": {},
  "final_editorial_quality_report": {},
  "prompt_versions": {},
  "repair_history": []
}
```

当质量报告需要后台统计、用户可见解释或长期分析时，再考虑新增独立表：

- `article_editorial_quality_reports`
- `article_claim_ledgers`
- `article_prompt_runs`
- `article_eval_runs`

## 5. 核心数据结构设计

### 5.1 `EditorialBrief`

`EditorialBrief` 是整篇文章的编辑总纲，来源于用户输入、平台、目标读者和系统默认策略。

```json
{
  "topic": "AI 如何改变个人知识管理",
  "target_audience": "有大量收藏和笔记但难以行动的中文自媒体读者",
  "target_platform": "wechat_longform",
  "reader_pain_points": [
    "收藏很多内容却很少回看",
    "笔记系统复杂但无法转化为行动",
    "工具越用越多，真正产出越来越少"
  ],
  "reader_desired_outcome": "用 AI 把收藏、笔记和复盘转成可执行行动",
  "content_promise": "读完后能搭建一套轻量知识管理闭环",
  "tone_profile": {
    "voice": "亲切、自然、有经验感",
    "avoid": ["报告腔", "营销腔", "论文腔", "空泛口号"]
  },
  "emotional_direction": "先共鸣，再启发，最后给行动信心",
  "trust_boundary": "不编造数据，不使用未验证绝对结论"
}
```

### 5.2 `TitleCandidate` 扩展

在当前 `TitleCandidate` 基础上扩展：

```json
{
  "id": "title_1",
  "title": "收藏了 300 篇文章却从没用起来？我用 AI 重做了一套知识管理闭环",
  "style": "痛点悬念型",
  "reason": "用具体场景击中收藏过载痛点，并承诺给出行动闭环。",
  "pain_point": "收藏很多但无法转化为行动",
  "curiosity_gap": "AI 如何重做知识管理闭环",
  "reader_promise": "读者能获得一套可照做的方法",
  "attraction_score": 92,
  "relevance_score": 94,
  "specificity_score": 90,
  "platform_fit_score": 88,
  "clickbait_risk": "low",
  "truthfulness_risk": "low"
}
```

标题推荐规则：

```text
title_score =
  pain_point_score * 0.20
  + curiosity_score * 0.18
  + reader_promise_score * 0.18
  + specificity_score * 0.14
  + relevance_score * 0.18
  + platform_fit_score * 0.12
  - clickbait_penalty
  - truthfulness_penalty
```

### 5.3 `ReaderJourneyPlan`

`ReaderJourneyPlan` 是大纲之前或大纲之内的读者体验蓝图。

```json
{
  "opening_hook": {
    "scene": "看到好文章立刻收藏，想着周末再看，三个月后还躺在收藏夹里",
    "emotion": "熟悉、无奈、轻微自嘲",
    "conflict": "信息越存越多，行动越来越少",
    "transition": "真正的问题不是资料不够，而是缺少把资料转成行动的闭环"
  },
  "journey": [
    {
      "rhythm_role": "pain",
      "reader_question": "为什么我的知识管理总是失效？",
      "emotional_beat": "共鸣",
      "expected_effect": "读者愿意继续读下去"
    },
    {
      "rhythm_role": "insight",
      "reader_question": "AI 能改变的到底是什么？",
      "emotional_beat": "启发",
      "expected_effect": "读者获得新视角"
    },
    {
      "rhythm_role": "method",
      "reader_question": "我具体应该怎么做？",
      "emotional_beat": "行动信心",
      "expected_effect": "读者能马上尝试"
    }
  ],
  "closing_reflection": {
    "return_to_scene": true,
    "core_feeling": "从收藏到行动，改变来自一个小闭环",
    "light_action": "今天把一条收藏内容转成一个具体任务",
    "interaction_question": "你收藏夹里最想重新用起来的一条内容是什么？"
  }
}
```

### 5.4 `OutlineSection` 扩展

```json
{
  "id": "section_1",
  "title": "为什么收藏越多，行动反而越少",
  "goal": "引出知识管理失效的真实痛点",
  "rhythm_role": "pain",
  "emotional_beat": "共鸣和轻微刺痛",
  "core_claim": "问题不是资料不足，而是输入和行动之间断裂。",
  "key_points": ["收藏冲动", "回看困难", "行动缺口"],
  "example_requirement": {
    "required": true,
    "type": "daily_scene",
    "description": "用收藏文章、截屏、笔记堆积的日常场景举例"
  },
  "evidence_requirement": {
    "risk_level": "low",
    "source_required": false,
    "reason": "主要是经验性观察，不涉及具体事实数据"
  },
  "visual_hint": "收藏夹堆积和行动任务断裂的对比图",
  "visual_role": "contrast",
  "reader_takeaway": "读者意识到自己不是不努力，而是缺少转化机制",
  "expected_words": 650
}
```

### 5.5 `ClaimLedger`

`ClaimLedger` 用于控制事实可信度。

```json
{
  "claims": [
    {
      "claim_id": "claim_1",
      "section_id": "section_2",
      "claim_text": "AI 可以帮助用户自动摘要、结构化归档和生成行动建议。",
      "claim_type": "capability",
      "risk_level": "medium",
      "requires_source": false,
      "verification_status": "allowed_general_claim",
      "rewrite_action": "keep"
    },
    {
      "claim_id": "claim_2",
      "section_id": "section_2",
      "claim_text": "某工具能提升 300% 效率。",
      "claim_type": "metric",
      "risk_level": "high",
      "requires_source": true,
      "verification_status": "unverified",
      "rewrite_action": "remove_or_soften"
    }
  ]
}
```

高风险事实包括：

- 具体数字、比例、排名、价格、日期、政策、法规。
- 医学、法律、金融、投资建议。
- 产品能力、第三方机构、人物观点。
- 未确认发布、未确认事件、强因果结论。

处理策略：

- 有来源：保留并记录 source。
- 无来源但风险低：改为经验性表达。
- 无来源且风险高：删除或要求人工确认。

### 5.6 `VisualNarrativePlan`

在现有 `VisualSlotPlan` 上增加叙事字段。

```json
{
  "slot_id": "asset_slot_1",
  "target_block_id": "section_1_p1",
  "story_role": "scene",
  "reader_effect": "让读者代入收藏夹堆积的日常场景",
  "visual_specificity": "high",
  "avoid_generic_stock": true,
  "caption_strategy": "共鸣型",
  "caption": "很多人的知识管理问题，不是没有收藏，而是收藏之后再也没有下一步。",
  "vision_check_required": false
}
```

`story_role` 枚举建议：

- `scene`：开篇日常场景。
- `contrast`：痛点对比。
- `proof`：案例或事实证明。
- `structure`：流程、框架、步骤。
- `emotion`：情绪共鸣。
- `summary`：结论总结。
- `cta`：互动或行动引导。

## 6. 智能体详细设计

### 6.1 标题生成 Agent 增强

#### 输入

- 用户输入：`topic`、`audience`、`tone`、`target_platform`、`expected_length`。
- `EditorialBrief`。
- 目标平台标题策略。

#### 输出

- 2 到 6 个标题候选。
- 每个标题候选包含痛点、悬念、承诺、风险和评分。
- 推荐标题和推荐原因。

#### 生成规则

- 至少生成 1 个痛点悬念型标题。
- 至少生成 1 个场景代入型标题。
- 至少生成 1 个观点冲突型标题。
- 不允许使用无法兑现的绝对承诺，例如“彻底解决”“保证爆款”。
- 如果标题包含具体数字，必须说明数字来自用户输入、事实来源或修辞场景；否则标记 `truthfulness_risk=medium/high`。

#### 质量门

`TitleQualityGate` 检查：

- 是否明确击中读者痛点。
- 是否有悬念但不标题党。
- 是否足够具体。
- 是否能和正文承诺对齐。
- 是否存在事实夸大。
- 是否适合目标平台。

失败处理：

- 分数低于阈值：重写标题候选。
- 标题党风险高：保留标题意图但降低夸张程度。
- 事实风险高：删除具体数字或改为经验性表达。

### 6.2 大纲生成 Agent 增强

#### 输入

- 已确认标题。
- `EditorialBrief`。
- `ReaderJourneyPlan`。
- 标题承诺和读者痛点。

#### 输出

- 增强版 `OutlineResult`。
- 每节包含 `rhythm_role`、`emotional_beat`、`core_claim`、`example_requirement`、`evidence_requirement`、`visual_role` 和 `reader_takeaway`。

#### 生成规则

大纲必须覆盖以下叙事结构：

```text
开篇场景
-> 痛点共鸣
-> 关键洞察
-> 具体实例
-> 方法拆解
-> 误区提醒或边界
-> 走心结尾
```

根据文章类型可裁剪，但必须至少包含：

- 1 个痛点共鸣段。
- 1 个明确观点段。
- 1 个具体例子段。
- 1 个可执行方法段。
- 1 个结尾互动段。

#### 质量门

`OutlineQualityGate` 检查：

- 是否兑现标题承诺。
- 是否有节奏变化。
- 是否每节职责清晰。
- 是否有实例和行动建议。
- 是否存在重复章节。
- 是否把高风险事实标记出来。
- 是否给图片规划留下足够语义位置。

### 6.3 正文创作 Agent 增强

#### 输入

- 已确认大纲。
- `EditorialBrief`。
- `ReaderJourneyPlan`。
- 当前章节的 `OutlineSection`。
- 前文摘要，避免重复。

#### 输出

- 每节 Markdown。
- 每节局部质量报告。
- 事实声明初步列表。

#### 写作规则

每节必须满足“四件套”：

```text
真实场景或感受
明确观点
具体例子
可执行建议
```

开篇必须满足：

```text
日常经历切入
读者情绪共鸣
问题冲突
自然引出主题
不使用空泛行业背景句
```

正文语气要求：

- 使用自然中文。
- 段落短小，单段建议 1 到 3 句。
- 避免连续长段。
- 避免报告腔、宣传腔、论文腔。
- 少用机械的“首先、其次、最后”。
- 允许适度使用“你可能会”“这时候”“真正的问题是”等亲切表达。

结尾必须满足：

```text
回扣开篇场景
提炼真实感悟
承认改变不容易
给一个轻量行动
抛出互动问题
```

#### 质量门

`BodyQualityGate` 检查：

- 开篇代入感。
- 每节是否有观点。
- 每节是否有具体例子。
- 是否存在空泛词堆叠。
- 是否段落过长。
- 是否语气自然。
- 是否覆盖大纲关键点。
- 是否出现高风险事实。
- 是否结尾有共鸣和互动。

失败处理：

- 开篇不合格：只重写开篇。
- 某节实例缺失：只重写该节补例子。
- 某节过空泛：只重写该节并要求增加场景和动作。
- 段落过长：做可读性重排，不改变核心内容。
- 高风险事实：进入 `ClaimLedger` 处理。

### 6.4 配图分析 Agent 增强

#### 输入

- 完整正文。
- Markdown 语义段落。
- `ReaderJourneyPlan`。
- `VisualNarrativePlan` 初始策略。
- 会员 provider 权益和 slot 上限。

#### 输出

- 增强版 `VisualAssetPlan`。
- 每个 slot 绑定正文段落，并包含叙事角色和读者效果。

#### 生成规则

- 图片必须绑定具体正文段落。
- 图片不能全部集中在开头或结尾。
- 不允许插入纯装饰图。
- 每张图片必须说明对读者的作用。
- 方法段优先使用流程图、步骤图、清单图或结构图。
- 情绪段可使用场景图或共鸣型图片。
- 高风险事实段的图片必须有更严格的实体校验。
- 移动端优先减少无信息价值图片。

#### 质量门

`VisualNarrativeGate` 检查：

- `target_block_id` 是否存在。
- `anchor_hash` 是否匹配。
- 图片密度是否合理。
- 是否存在泛图库风险。
- `story_role` 是否和段落内容一致。
- caption 是否解释图片和正文关系。
- 是否需要 vision 校验。

失败处理：

- 锚点不存在：重映射到最接近段落或触发配图计划修复。
- 泛图库风险高：改用 SVG/图表/生成图或更具体搜索词。
- 图片过密：删除低价值 slot。
- 后半篇无图：为方法或总结段补结构图。

### 6.5 配图生成 Agent 增强

#### 输入

- 通过 `VisualNarrativeGate` 的 `VisualAssetPlan`。
- provider 策略、会员权益、额度、API key、fallback policy。
- 图片质量阈值和 vision 校验策略。

#### 输出

- `Asset` 记录。
- `AssetPlacementResult`。
- 图片质量报告。
- 视觉内容确认结果。

#### 生成规则

继续沿用现有 `VisualAssetOrchestrator`：

```text
strategy.decide
-> collect_candidates
-> rank_candidates
-> VisualQualityGate
-> generate_payload
-> storage
-> persist asset
-> placement
```

新增 `VisionQualityGate`：

- 对真实图库图片、AI 生图和高风险实体图进行视觉理解检查。
- 检查图片是否真的包含 `must_include` 中的核心实体。
- 检查是否出现 `must_avoid` 中的元素。
- 检查是否有明显水印、logo、低清晰度、文字遮挡。
- 检查图片是否符合 `story_role`。

Vision 检查结果写入 `assets.metadata_json.quality_gate.vision`。

## 7. 质量门与修复策略

### 7.1 质量门总览

| 阶段 | 质量门 | 主要检查 | 失败处理 |
| --- | --- | --- | --- |
| 标题后 | `TitleQualityGate` | 痛点、悬念、承诺、标题党、事实夸大 | 重写标题或降调 |
| 大纲后 | `OutlineQualityGate` | 节奏、职责、实例、事实要求、标题承诺 | 修复大纲 |
| 正文每节后 | `SectionQualityGate` | 观点、例子、段落长度、语气、事实风险 | 局部重写 |
| 正文完成后 | `BodyQualityGate` | 开篇、整体节奏、重复、结尾互动 | 局部修复 |
| 配图计划后 | `VisualNarrativeGate` | 锚点、图片密度、叙事角色、caption | 修复 slot |
| 图片入库前 | `VisualQualityGate` / `VisionQualityGate` | 语义、授权、安全、实体、泛图库 | 换候选或 fallback |
| 版本落库前 | `FinalEditorialQualityGate` | 全文质量、可信度、图片价值、读者体验 | 阻断或局部修复 |

### 7.2 修复次数限制

每个阶段最多自动修复 2 次：

- 第 1 次：针对具体失败项修复。
- 第 2 次：降低目标复杂度，优先保证可读、可信和完整。
- 仍失败：使用 fallback 或进入人工审阅状态。

修复历史写入：

```json
{
  "repair_history": [
    {
      "stage": "body_section",
      "section_id": "section_2",
      "reason": "example_missing",
      "attempt": 1,
      "action": "rewrite_section_with_example"
    }
  ]
}
```

### 7.3 阻断规则

以下情况不得自动发布为 completed 版本：

- 高风险事实未验证且未降调。
- 图片授权策略为 blocked 或 all-rights-reserved。
- 图片安全标签不适合自动插入。
- 文章正文为空、严重跑题或缺少标题承诺内容。
- 所有配图均失败且用户要求必须配图。

## 8. 结构化输出与 Prompt 版本化

### 8.1 Prompt 目录

建议新增：

```text
backend/app/ai/prompts/
  title_agent_v1.md
  outline_agent_v1.md
  body_agent_v1.md
  asset_analysis_agent_v1.md
  title_repair_v1.md
  outline_repair_v1.md
  body_repair_v1.md
  editorial_quality_gate_v1.md
```

### 8.2 运行审计字段

每次模型调用记录：

```json
{
  "agent_name": "title_agent",
  "prompt_version": "title_agent_v1",
  "prompt_hash": "sha256:...",
  "schema_name": "TitleResult",
  "schema_version": "v2",
  "model": "deepseek-v4-flash",
  "provider": "deepseek",
  "temperature": 0.4,
  "transport_retries": 1,
  "semantic_retries": 0,
  "finish_reason": "stop"
}
```

### 8.3 Provider-aware 结构化输出策略

| Provider | 策略 |
| --- | --- |
| DeepSeek JSON Output | 使用 `response_format={"type":"json_object"}`，prompt 中包含 JSON 示例，设置合理 `max_tokens`，处理空 content 和截断。 |
| DeepSeek strict function calling | 对适合工具调用的结构化输出预留 beta strict mode，schema 必须符合 DeepSeek 支持范围。 |
| OpenAI Structured Outputs | 优先使用 `json_schema` + `strict: true` 或 SDK Pydantic parse。 |
| 本地 fallback | 使用确定性 fallback，但仍必须通过 Pydantic schema。 |

## 9. 图片精准度设计

### 9.1 图片选择分层

图片选择分为 5 层：

```text
叙事角色匹配
-> provider 策略匹配
-> metadata 语义匹配
-> 视觉内容匹配
-> 授权和安全匹配
```

只有全部通过，图片才进入正文。

### 9.2 Vision 检查触发条件

以下场景必须触发 vision 检查：

- `risk_level=high`。
- `must_include` 非空且包含地点、人物、动物、产品、品牌、机构。
- provider 为真实图库或 AI 生图。
- 图片用于 `proof` 或 `scene` 叙事角色。
- 候选 metadata 分数接近阈值。
- 用户开启高质量配图模式。

### 9.3 泛图库风险控制

泛图库风险包括：

- 与段落只有抽象相关，没有具体实体或场景。
- 图片看起来像通用办公、握手、会议、键盘、城市夜景，不能服务段落。
- caption 只能复述“这是一张相关配图”，无法解释图片价值。

处理策略：

- 优先改写 search query，加入具体实体、动作和场景。
- 对抽象概念优先使用 SVG、Mermaid、图表或原创生成图。
- 对方法段优先使用结构图，而不是真实照片。
- 对结尾段使用总结卡片或轻量情绪图，不使用无信息价值装饰图。

## 10. 读者体验设计

### 10.1 标题体验

标题应满足：

- 前 8 到 12 个字尽量出现核心痛点或关键词。
- 标题必须让读者知道“这和我有什么关系”。
- 悬念应来自真实问题，不来自夸张承诺。
- 不使用无法兑现的绝对化表达。

### 10.2 开篇体验

开篇应满足：

- 3 段内完成日常场景、情绪共鸣和主题引入。
- 不以“随着时代发展”“近年来”“在当今社会”开头。
- 不先讲宏大背景，再回到读者。
- 优先用一个读者熟悉的微小场景切入。

### 10.3 正文体验

正文应满足：

- 小标题可单独扫读。
- 段落短小，避免连续长段。
- 每节有一句核心观点。
- 关键方法可用列表或步骤。
- 每节至少有一个具体场景、例子、动作或判断。
- 语气自然，不用强营销话术。

### 10.4 图片体验

图片应满足：

- 图片必须有信息价值、解释价值或情绪价值。
- caption 必须说明图片和段落的关系。
- 移动端避免纯装饰图片。
- 图片不应打断阅读节奏。
- 方法和流程优先图表化。

### 10.5 结尾体验

结尾应满足：

- 回扣开篇场景。
- 提炼一个真实感悟。
- 给一个轻量行动建议。
- 抛出一个读者愿意回答的问题。
- 避免机械的“综上所述”。

## 11. 事件与可观测性

建议新增 SSE 事件：

| 事件 | 说明 |
| --- | --- |
| `editorial.brief.created` | 已生成文章编辑总纲。 |
| `editorial.title.checked` | 标题质量门完成。 |
| `editorial.outline.checked` | 大纲质量门完成。 |
| `editorial.body.section.checked` | 单节正文质量门完成。 |
| `editorial.claims.created` | 事实声明账本已生成。 |
| `editorial.claims.checked` | 高风险事实已处理。 |
| `editorial.visual.plan.checked` | 配图叙事质量门完成。 |
| `asset.vision.checked` | 图片视觉理解校验完成。 |
| `editorial.final.checked` | 最终全文质量门完成。 |
| `editorial.repair.started` | 某阶段开始自动修复。 |
| `editorial.repair.completed` | 某阶段自动修复完成。 |
| `editorial.review_required` | 自动修复失败，需要人工审阅。 |

后台可观测指标：

- 标题候选通过率。
- 大纲修复次数。
- 正文章节修复次数。
- 高风险 claim 数量。
- 图片 vision 拒绝率。
- 泛图库拒绝率。
- 最终质量门通过率。
- 平均生成耗时和成本。

## 12. 配置项设计

建议新增配置：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `EDITORIAL_INTELLIGENCE_ENABLED` | `false` | 是否启用文章质量增强层。 |
| `EDITORIAL_QUALITY_GATE_ENABLED` | `true` | 是否启用内容质量门。 |
| `EDITORIAL_MAX_REPAIR_ATTEMPTS` | `2` | 每阶段最大自动修复次数。 |
| `EDITORIAL_CLAIM_CHECK_ENABLED` | `true` | 是否启用事实声明检查。 |
| `EDITORIAL_VISION_CHECK_ENABLED` | `false` | 是否启用图片视觉校验。 |
| `EDITORIAL_MIN_FINAL_SCORE` | `75` | 最终质量门最低通过分。 |
| `EDITORIAL_PROMPT_VERSION` | `v1` | 默认 prompt 版本。 |
| `EDITORIAL_EVAL_MODE` | `disabled` | `disabled` / `sample` / `full`。 |

## 13. 测试与评估设计

### 13.1 自动化测试

后端测试应覆盖：

- `EditorialBrief` 生成和 schema 校验。
- 标题质量门对标题党和空泛标题的拒绝。
- 大纲质量门对缺少实例、缺少方法、节奏重复的拒绝。
- 正文质量门对空泛段落、长段落、实例缺失、开篇空泛的拒绝。
- `ClaimLedger` 对高风险事实的抽取和处理。
- `VisualNarrativeGate` 对无叙事价值图片 slot 的拒绝。
- `VisionQualityGate` 对实体不匹配图片的拒绝。
- 自动修复次数限制和 fallback。
- SSE 新事件顺序和 payload。

前端测试应覆盖：

- 工作台展示 editorial 质量事件。
- 人工审阅状态提示。
- 配图质量原因展示。
- 编辑器中图片 caption 和质量 metadata 展示。

### 13.2 Eval 数据集

建立 `backend/evals/editorial/`：

```text
title_eval_cases.jsonl
outline_eval_cases.jsonl
body_eval_cases.jsonl
visual_eval_cases.jsonl
final_article_eval_cases.jsonl
```

每条 eval case 包含：

- 输入选题。
- 目标读者。
- 平台。
- 期望风格。
- 参考优秀输出或评分 rubric。
- 禁止出现的问题。

### 13.3 评分 Rubric

最终文章评分：

| 维度 | 分值 | 说明 |
| --- | --- | --- |
| 标题点击吸引力 | 10 | 痛点、悬念、具体度、真实承诺。 |
| 开篇代入感 | 10 | 日常经历、情绪共鸣、自然引入。 |
| 观点密度 | 10 | 是否有明确、可记住的观点。 |
| 实例密度 | 10 | 是否有具体场景、案例或操作。 |
| 方法可执行性 | 10 | 读者能否照做。 |
| 事实可信度 | 15 | 高风险事实是否验证或降调。 |
| 可读性 | 10 | 段落、小标题、语气和扫读体验。 |
| 图片叙事价值 | 15 | 图片是否帮助理解、相信或共鸣。 |
| 结尾互动 | 10 | 是否有感悟、行动和互动问题。 |

最低通过分建议：75。

## 14. 分阶段实施计划

### Phase 1：结构化契约和 prompt 版本化

- 新增 editorial schemas。
- 新增 prompt 模板目录。
- 为现有模型调用记录 prompt version、schema version、model 和 retry。
- 扩展 `TitleResult`、`OutlineResult`、`VisualSlotPlan`。
- 不改变现有用户流程。

### Phase 2：标题、大纲、正文质量门

- 实现 `TitleQualityGate`。
- 实现 `OutlineQualityGate`。
- 实现 `BodyQualityGate`。
- 支持局部修复。
- 增加 SSE 质量事件。

### Phase 3：事实可信度和 ClaimLedger

- 实现事实声明抽取。
- 实现高风险事实规则。
- 实现降调、删除和人工审阅策略。
- 在最终质量门中阻断未处理高风险事实。

### Phase 4：图片叙事和视觉校验

- 扩展 `VisualNarrativePlan`。
- 实现 `VisualNarrativeGate`。
- 接入 vision 校验。
- 扩展 `assets.metadata_json.quality_gate`。

### Phase 5：Eval 和质量回归

- 建立标题、大纲、正文、图片和全文 eval 数据集。
- 增加本地 eval runner。
- 在模型、prompt、schema、provider 调整时运行回归。
- 输出质量趋势报告。

### Phase 6：LangGraph 迁移评估

满足以下条件时再考虑迁移：

- 当前 runner 中分支和恢复逻辑明显膨胀。
- HITL 节点超过标题、大纲、配图方案三个点。
- 节点级 checkpoint 和 resume 需求变强。
- 需要并行生成章节或多版本候选。

迁移原则：

- `run_id` 映射为 LangGraph `thread_id`。
- MySQL 仍是业务事实源。
- LangGraph checkpoint 只做执行恢复，不替代业务状态。
- SSE 事件语义保持兼容。

## 15. 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 质量门过多导致生成慢 | 用户等待变长 | 分阶段启用，低风险文章只启用轻量质量门。 |
| 自动修复循环增加成本 | 模型成本上升 | 限制每阶段修复次数，记录成本指标。 |
| 质量门过严导致文章失败 | 成功率下降 | 区分 warning 和 blocking，低风险问题不阻断。 |
| 事实检查误伤观点表达 | 文章变得保守 | 区分事实 claim 和观点 claim，对观点只要求降调。 |
| vision 校验成本高 | 图片生成变慢 | 只对高风险图片或高质量模式启用。 |
| schema 扩展破坏前端兼容 | 前端解析异常 | 新字段只追加，不移除旧字段；前端按可选字段消费。 |
| prompt 版本过多难维护 | 运营复杂 | prompt 版本集中注册，旧版本保留只读。 |

## 16. 验收标准

### 16.1 功能验收

- 创建文章后生成 `editorial_brief` 和 `reader_journey_plan`。
- 标题候选包含痛点、悬念、承诺和风险字段。
- 大纲章节包含节奏、情绪、实例、事实和图片角色字段。
- 正文能通过开篇、观点、实例、段落长度、自然语气和结尾质量门。
- 高风险事实能进入 `ClaimLedger` 并被处理。
- 配图计划包含叙事角色和读者效果。
- 图片质量报告包含现有质量门和可选 vision 校验结果。
- 最终文章写入 `final_editorial_quality_report`。

### 16.2 质量验收

使用 eval 集验证：

- 标题平均分不低于 80。
- 正文空泛表达拒绝率高于 90%。
- 实例缺失检测召回率高于 85%。
- 高风险事实识别召回率高于 85%。
- 图片段落匹配通过率高于 85%。
- 泛图库图片拒绝率高于 80%。
- 最终整文评分不低于 75。

### 16.3 工程验收

- 后端测试覆盖新增 schema、质量门、修复、claim、图片叙事和 vision 策略。
- 现有 AI 核心创作流程测试继续通过。
- 现有图片 provider 测试继续通过。
- 前端在未消费新字段时不报错。
- SSE 事件向后兼容。
- 不执行自动 git commit、push、PR 或部署，除非用户明确要求。

## 17. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-22 | v0.1 | 创建初版设计方案。 |

## 18. 参考资料

- LangGraph Python 文档：Context7 `/websites/langchain_oss_python_langgraph`
- OpenAI Structured Outputs：<https://developers.openai.com/api/docs/guides/structured-outputs>
- OpenAI Evals：<https://developers.openai.com/api/docs/guides/evals>
- OpenAI Images and Vision：<https://developers.openai.com/api/docs/guides/images-vision>
- DeepSeek JSON Output：<https://api-docs.deepseek.com/guides/json_mode/>
- DeepSeek Function Calling strict mode：<https://api-docs.deepseek.com/guides/function_calling/>
- Anthropic Building Effective Agents：<https://www.anthropic.com/engineering/building-effective-agents>
- Google people-first content：<https://developers.google.com/search/docs/fundamentals/creating-helpful-content>
- Nielsen Norman Group F-shaped reading pattern：<https://www.nngroup.com/articles/f-shaped-pattern-reading-web-content/>
- Nielsen Norman Group mobile images：<https://www.nngroup.com/videos/mobile-images/>
