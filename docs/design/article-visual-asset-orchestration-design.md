# 文章配图语义匹配与正文内编排设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章正文语义分析、配图槽位规划、图库采集、AI 生图、候选素材评估、正文内图片插入、素材元数据与前端编辑器展示
- 创建日期：2026-05-20
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-20 | Review | 创建文章配图语义匹配与正文内编排正式设计方案，重点解决图片与正文内容不匹配、图片集中出现在文章顶部或尾部的问题。 |
| v0.2 | 2026-05-20 | Approved | 用户明确要求根据当前设计文档进行完整开发实现，设计进入执行状态。 |

## 1. 背景与问题

### 1.1 背景

当前 AI 图文创作流程已经具备标题生成、大纲生成、正文生成、配图分析、配图生成、素材落库和编辑器预览能力。后端已经可以根据 `visual_preference` 调用 Pexels 或生成 SVG fallback，并把素材写入 `assets` 表；前端编辑器也能展示 `/generated-assets` 下的图片预览。

但是当前配图能力仍然停留在“生成了图片”的最小闭环，并没有达到图文创作平台需要的“图片理解正文、图片贴合段落、图片放在正确位置”的产品目标。尤其在真实文章场景中，配图不是一个附属素材列表，而是正文表达的一部分。图片必须服务当前段落的理解、情绪、解释或传播，而不能只根据标题泛泛搜索或生成。

### 1.2 当前主要问题

#### 1.2.1 图片与文章内容不匹配

当前配图规划阶段主要使用文章标题和大纲，虽然函数参数中已经传入 `BodyResult`，但正文内容没有被真正用于配图语义分析。实际效果是：

- 搜索词过于宽泛，常常只和标题有关，不和具体段落有关。
- Pexels 当前实现只请求首张候选图，缺少候选池、筛选、语义打分和重试。
- SVG fallback 使用固定概念图模板，容易出现“所有文章都长得类似”的问题。
- 图片 caption 和 alt text 常来自规划阶段的笼统描述，无法解释图片和当前段落的关系。
- 图库无法满足精确语义时，没有明确升级到 AI 生图或图表生成的判断机制。

#### 1.2.2 图片位置不符合正文语义

当前最终 Markdown 采用统一追加方式，把所有素材集中追加到“配图建议”区域。前端又会从 Markdown 中提取图片并集中预览，导致用户看到图片出现在文章顶部或独立区域，而不是跟随对应段落。

这会产生几个明显问题：

- 用户无法理解每张图对应哪一段文字。
- 图片和当前可见段落语义脱节。
- 文章发布到公众号、网站或 HTML 后结构不自然。
- 后续手动替换、重新生成、局部重写时，缺少稳定的段落锚点。

### 1.3 根因总结

当前不是单个 provider 或单张图片质量问题，而是缺少完整的“正文语义驱动配图编排系统”。系统需要从“先生成图片，再附加到文章”升级为“先理解正文，再规划图片，再选择或生成图片，最后确定性插入正文”。

## 2. 设计目标

### 2.1 核心目标

- AI 必须基于最终正文内容规划配图，而不是只基于标题或大纲。
- 每个配图槽位必须绑定到具体章节、段落和稳定锚点。
- 图片的搜索词、生成 prompt、alt text、caption 必须来自当前段落语义。
- 图库图片必须经过候选池筛选和语义匹配评分，不能直接取第一张。
- 当图库无法满足语义要求时，系统应自动切换到 SVG、Mermaid 或 AI 生图。
- 图片必须插入正文中最合适的位置，禁止默认集中放在文章顶部或尾部。
- 最终 Markdown、`content_json` 和 `assets.metadata_json` 都必须保留图片位置和匹配证据。
- 前端编辑器必须按正文内联位置渲染图片，并支持后续定位、替换和重新生成。

### 2.2 质量目标

- 相关性：每张图片必须能解释它为什么出现在对应段落附近。
- 可追踪：每张图片保存候选来源、匹配分、选择理由和失败原因。
- 可降级：外部 provider 失败时，文章可以完成，但不能用低质量图片污染正文。
- 可编辑：用户后续可以定位图片、替换图片、重新生成图片或移动图片。
- 可测试：插入位置、候选筛选、降级策略和事件输出必须可自动化验证。

### 2.3 非目标

本设计不在首批实现以下能力：

- 高级图片编辑、局部重绘和多轮精修。
- 完整图片版权审核平台。
- 团队素材库、品牌素材库和企业视觉规范。
- 多平台发布后的平台级排版适配。
- 图片相似度模型的自训练或向量库召回。

## 3. 外部依据与技术假设

### 3.1 OpenAI Structured Outputs

OpenAI 官方文档支持通过 JSON Schema 约束模型输出，使模型返回严格结构化结果。配图规划、候选评分和插入位置选择都应使用结构化输出，而不是让模型直接拼接 Markdown。

参考地址：

- https://developers.openai.com/api/docs/guides/structured-outputs
- https://developers.openai.com/api/docs/guides/images-vision

### 3.2 Pexels API

Pexels Search API 支持 `query`、`orientation`、`locale`、`page`、`per_page` 等参数。当前实现只取 `per_page=1` 不适合高质量配图；设计上应提高候选数量，并结合 `alt`、尺寸、摄影师信息、颜色和语义评估做二次筛选。

参考地址：

- https://www.pexels.com/api/documentation/

### 3.3 Gemini 图片生成

Gemini 图片生成能力可用于图库无法满足的原创配图、概念视觉和特定场景生图。后续接入 Nano Banana / Gemini Image provider 时，应使用正文段落语义、风格约束、禁止元素和图片比例参数生成图片。

参考地址：

- https://ai.google.dev/gemini-api/docs/image-generation

### 3.4 当前项目技术假设

- 当前后端继续使用 FastAPI、SQLAlchemy、Pydantic、异步 runner 和 `article_run_events`。
- 当前 AI 文本结构化调用继续沿用 `AIClient.complete_json`，后续可以升级为严格 JSON Schema。
- 当前素材表继续使用 `assets.metadata_json` 承载扩展字段，首批可以不强制新增数据库列。
- 当前文章版本仍保存 `content_markdown` 和 `content_json`，但 `content_json` 应从简单 `assets` 列表升级为可定位的内容结构。
- 当前前端编辑器使用 Vue 3、Tiptap 和素材侧栏，后续应支持正文内联图片渲染和图片块操作。

## 4. 总体设计原则

### 4.1 正文优先

配图规划必须发生在正文生成完成之后。标题和大纲只能作为上下文，不能替代正文段落。图片要跟随具体段落，而不是跟随抽象标题。

### 4.2 位置是结构化数据

图片插入位置不能只靠 Markdown 文本拼接。系统必须保存：

- `section_id`
- `paragraph_index`
- `anchor_hash`
- `insert_after_block_id`
- `placement_kind`
- `placement_reason`

这些字段应同时写入 `content_json` 和 `assets.metadata_json`。

### 4.3 候选素材不等于最终素材

图库搜索、AI 生图和 SVG 生成都可能产生多个候选。候选只用于评估和选择，只有最终选中的素材才写入正文并进入稳定展示。未选中候选可以短期保存在事件或 metadata 中，但不应全部上传对象存储。

### 4.4 低匹配图片宁可不插

如果候选图片与段落语义明显不匹配，系统应降级、重试或跳过该槽位，而不是为了“有图”强行插入低质量图片。对于文章质量而言，错图比缺图更糟。

### 4.5 插入由程序确定性完成

AI 负责结构化分析和决策，程序负责最终 Markdown / Tiptap JSON 组装。禁止让模型直接返回完整最终 Markdown 来替换正文，避免正文被意外改写、段落丢失或图片位置漂移。

## 5. 总体架构

### 5.1 架构总览

```mermaid
flowchart TD
    Body["正文生成完成\nBodyResult"] --> Parser["Markdown 语义解析\n章节 / 段落 / 锚点"]
    Parser --> Planner["配图语义规划 Agent\nVisualSlotPlan"]
    Planner --> Policy["Provider 策略选择\n权益 / 额度 / 场景 / 成本"]
    Policy --> Search["图库候选采集\nPexels / 后续图库"]
    Policy --> Diagram["图表生成\nMermaid / SVG"]
    Policy --> ImageGen["AI 生图\nGemini / OpenAI Image"]
    Search --> Ranker["候选语义评估与打分"]
    Diagram --> Ranker
    ImageGen --> Ranker
    Ranker --> Selector["最终素材选择\n阈值 / 去重 / 降级"]
    Selector --> Persist["素材持久化\nAsset / storage_url / metadata"]
    Persist --> Composer["正文编排器\n按锚点插入 figure"]
    Composer --> Version["ArticleVersion\ncontent_markdown / content_json"]
    Composer --> Events["SSE 事件\nasset.* / placement.*"]
```

### 5.2 核心模块划分

| 模块 | 建议位置 | 责任 |
| --- | --- | --- |
| Markdown 语义解析器 | `backend/app/services/markdown_semantics.py` | 将正文 Markdown 解析为章节、段落、列表、引用等稳定 block，并生成锚点。 |
| 配图规划服务 | `backend/app/services/asset_planning.py` | 调用 AI，根据正文 block 生成 `VisualSlotPlan`。 |
| Provider 策略选择器 | `backend/app/services/asset_provider_policy.py` | 根据用户偏好、权益、额度、段落类型和成本选择 provider。 |
| 候选采集服务 | `backend/app/services/asset_generation.py` | 扩展现有 `AssetGenerator`，支持候选池、图库搜索、SVG、Mermaid、AI 生图。 |
| 候选评估服务 | `backend/app/services/asset_selection.py` | 对候选素材进行规则评分和 AI 语义评分，选择最终素材。 |
| 正文编排器 | `backend/app/services/article_composer.py` | 根据 placement 结果确定性插入 Markdown 图片块和 `content_json` 图片块。 |
| 前端正文渲染 | `frontend/src/components/ArticleEditorPane.vue` | 从集中图片预览改为正文内联渲染，并保留素材定位能力。 |
| 素材侧栏 | `frontend/src/components/AssetStrategyPanel.vue` | 展示素材清单、匹配分、所属段落、来源和替换入口。 |

## 6. 核心数据结构设计

### 6.1 Markdown 语义 block

正文生成后，后端先解析 Markdown，形成稳定 block 列表。首版不需要完整 Markdown AST，可先覆盖标题、段落、列表、引用和代码块。

```python
class MarkdownSemanticBlock(BaseModel):
    block_id: str
    section_id: str
    section_title: str
    block_type: Literal["heading", "paragraph", "list", "blockquote", "code", "image"]
    paragraph_index: int | None = None
    text: str
    excerpt: str
    anchor_hash: str
    start_offset: int
    end_offset: int
    word_count: int
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `block_id` | 稳定块 ID，例如 `section_2_p3`。 |
| `section_id` | 来源章节 ID，沿用大纲章节 ID。 |
| `paragraph_index` | 章节内段落序号，用于插入位置。 |
| `anchor_hash` | 根据段落文本规范化后生成的短 hash，用于检测正文漂移。 |
| `excerpt` | 给 AI 和前端展示的段落摘要，避免传输过长正文。 |
| `start_offset` / `end_offset` | 原始 Markdown 中的位置，便于确定性插入。 |

### 6.2 配图槽位计划

新的配图计划应从当前 `AssetSlot` 升级为 `VisualSlotPlan`。

```python
class VisualSlotPlan(BaseModel):
    slot_id: str
    section_id: str
    target_block_id: str
    paragraph_index: int
    anchor_hash: str
    paragraph_excerpt: str
    visual_intent: str
    visual_type: Literal[
        "real_photo",
        "generated_image",
        "diagram",
        "icon",
        "chart",
        "concept_svg",
    ]
    placement_kind: Literal["hero", "inline", "section_end"]
    insertion_rule: Literal["after_paragraph", "after_heading", "after_list", "section_end"]
    search_queries: list[str]
    generation_prompt: str
    negative_prompt: str | None = None
    alt_text: str
    caption: str
    provider_preference: list[str]
    aspect_ratio: str = "16:9"
    must_include: list[str] = []
    must_avoid: list[str] = []
    match_threshold: int = 75
    priority: int
```

关键约束：

- `paragraph_excerpt` 必须来自正文段落，不能由模型凭空生成。
- `caption` 必须说明图片和段落之间的关系。
- `placement_kind=hero` 只允许一张，并且必须和整篇文章主视觉有关。
- `search_queries` 至少包含 1 个中文 query 和 1 个英文 query。Pexels 等国际图库优先使用英文 query，中文 query 可用于本地图库或后续搜索。
- `provider_preference` 必须经过权益过滤，模型不能规划用户无权使用的 provider。

### 6.3 候选素材

```python
class AssetCandidate(BaseModel):
    candidate_id: str
    slot_id: str
    provider: str
    asset_type: str
    preview_url: str | None = None
    source_url: str | None = None
    source_title: str | None = None
    source_alt: str | None = None
    author_name: str | None = None
    author_url: str | None = None
    width: int | None = None
    height: int | None = None
    avg_color: str | None = None
    raw_metadata: dict
```

候选素材只代表“可能可用”，不直接进入正文。

### 6.4 候选评估结果

```python
class AssetMatchAssessment(BaseModel):
    candidate_id: str
    slot_id: str
    semantic_score: int
    visual_quality_score: int
    placement_fit_score: int
    source_reliability_score: int
    duplication_penalty: int
    final_score: int
    passed: bool
    selected_reason: str | None = None
    rejected_reason: str | None = None
```

评分建议：

| 评分项 | 权重 | 说明 |
| --- | --- | --- |
| `semantic_score` | 45% | 图片内容是否匹配当前段落语义。 |
| `visual_quality_score` | 20% | 清晰度、构图、比例、是否适合文章阅读。 |
| `placement_fit_score` | 20% | 是否适合放在目标段落之后。 |
| `source_reliability_score` | 10% | 来源、作者、授权和可访问性。 |
| `duplication_penalty` | -5% 到 -20% | 和其他图片过于相似时扣分。 |

### 6.5 最终插入结果

```python
class AssetPlacementResult(BaseModel):
    slot_id: str
    asset_id: str
    section_id: str
    target_block_id: str
    paragraph_index: int
    anchor_hash: str
    insert_after_block_id: str
    markdown: str
    placement_reason: str
    match_score: int
```

## 7. 工作流设计

### 7.1 阶段一：正文语义解析

输入：

- `BodyResult.sections`
- `BodyResult.full_markdown`
- `OutlineResult.outline`

处理步骤：

1. 按二级标题将正文切分为章节。
2. 将每个章节切分为语义 block。
3. 过滤过短段落、纯过渡段、纯列表标题和已有图片。
4. 为每个段落生成 `block_id`、`paragraph_index` 和 `anchor_hash`。
5. 把 block 列表写入 `run.state_json["body_semantic_blocks"]`。

输出：

- `list[MarkdownSemanticBlock]`
- SSE 事件：`asset.semantic_blocks.created`

### 7.2 阶段二：AI 配图语义规划

输入：

- 文章标题
- 大纲
- 正文语义 block 列表
- 用户配图偏好
- 用户权益与额度
- 目标平台

规划原则：

- 优先为信息密度高、解释价值高、情绪转折明显的段落规划图片。
- 不为每个章节强制配图。
- 长文默认 2-5 张图，短文默认 1-2 张图。
- 如果文章第一段需要主视觉，可规划 `placement_kind=hero`，否则不要把图片放在文章最顶部。
- 每个配图槽必须绑定目标段落，不允许只绑定章节标题。

输出：

- `VisualAssetPlan`
- SSE 事件：`asset.plan.created`

### 7.3 阶段三：Provider 策略选择

策略选择器根据 `visual_type` 和 `provider_preference` 做最终 provider 决策。

| 内容场景 | 优先 provider | 降级 provider |
| --- | --- | --- |
| 城市、人物、办公、自然、生活方式 | `pexels` | `generated_image`、`concept_svg` |
| 抽象方法论、模型、关系解释 | `mermaid`、`concept_svg` | `generated_image` |
| 步骤、流程、系统架构 | `mermaid` | `concept_svg` |
| 品牌化封面、原创概念视觉 | `nano_banana`、`openai_image` | `concept_svg` |
| 小标题图标、列表视觉增强 | `iconify` | `concept_svg` |

如果用户没有对应权益：

- `nano_banana` 降级为 `pexels`、`svg` 或跳过。
- 高成本 AI 生图不应自动执行。
- 免费用户可以保留“可升级生成”的槽位提示，但最终文章不插入不可用图片。

### 7.4 阶段四：候选素材采集

#### Pexels 候选池

首版建议：

- 每个 slot 最多使用 2 个 query。
- 每个 query 请求 `per_page=12`，后续可按额度调到 20。
- `orientation` 默认 `landscape`，移动端封面可支持 `portrait`。
- `locale` 中文文章默认 `zh-CN`，但英文 query 可继续使用 `en-US` 或不显式指定。
- 保存 `id`、`url`、`src`、`alt`、`photographer`、`photographer_url`、`avg_color`、`width`、`height`。
- 不直接下载所有候选图，只下载最终选中的图片。

#### SVG / Mermaid 候选

适合解释型段落。AI 不直接输出任意 SVG，而是输出受控 JSON 或 Mermaid 源码：

- Mermaid 源码必须限制图类型、节点数量和文本长度。
- SVG 必须通过后端模板渲染，禁止 `script`、`foreignObject`、事件属性和外部链接。
- SVG 文案必须来自段落摘要和视觉意图。

#### AI 生图候选

适合图库无法满足的原创场景。生图 prompt 必须包含：

- 目标段落摘要。
- 图片想表达的核心信息。
- 画面主体、环境、动作和风格。
- 比例，例如 `16:9`。
- 禁止元素，例如品牌 logo、真实人物肖像、错误文字、水印、暴力或敏感内容。
- 不要在图内生成大量文字，除非 provider 明确具备可靠文字渲染能力。

### 7.5 阶段五：候选评估与选择

候选选择采用“规则初筛 + AI 语义评估 + 阈值判断”。

规则初筛：

- 图片宽高不足则剔除。
- 与已选图片来源 ID 重复则剔除。
- `alt` 或标题明显无关则降权。
- provider 返回异常、水印明显、无法下载则剔除。

AI 语义评估：

- 输入段落 excerpt、visual intent、candidate alt、source title、必要时输入候选图片 URL。
- 输出 `AssetMatchAssessment`。
- 使用结构化 JSON 输出并做 Pydantic 校验。

通过阈值：

- `final_score >= match_threshold` 才可选中。
- `semantic_score < 70` 时，即使整体分较高也不能通过。
- 所有候选失败时进入 provider fallback。
- fallback 后仍失败时跳过该 slot，并记录 `asset.slot.skipped`。

### 7.6 阶段六：素材持久化

最终选中后才执行持久化：

1. 下载或生成最终图片文件。
2. 检查文件大小、MIME 类型和扩展名。
3. 首版写入 `GENERATED_ASSETS_DIR`。
4. 后续接入对象存储时上传到 S3/COS 兼容存储。
5. 写入 `Asset` 记录。
6. 在 `metadata_json` 保存完整 placement、candidate、assessment 和 provider 信息。

`Asset.metadata_json` 建议结构：

```json
{
  "slot_id": "asset_slot_2",
  "section_id": "section_2",
  "target_block_id": "section_2_p3",
  "paragraph_index": 3,
  "anchor_hash": "a8f2c91e",
  "placement_kind": "inline",
  "insertion_rule": "after_paragraph",
  "visual_intent": "展示深圳科技建筑与城市创新氛围",
  "search_queries": ["深圳 科技 建筑 城市创新", "Shenzhen technology architecture skyline"],
  "selected_candidate_id": "pexels_123",
  "match_score": 86,
  "selected_reason": "图片主体为现代城市建筑，与段落中的科技地标表达一致。",
  "rejected_candidates": [
    {
      "candidate_id": "pexels_456",
      "score": 58,
      "reason": "图片是普通办公桌，缺少深圳城市和建筑语义。"
    }
  ],
  "alt_text": "深圳现代科技建筑外观",
  "caption": "现代建筑强化了段落中关于深圳科技创新氛围的表达。",
  "persistence_status": "local_downloaded"
}
```

### 7.7 阶段七：正文内确定性插入

正文编排器根据 `AssetPlacementResult` 插入图片块。插入逻辑必须满足：

- 默认插入目标段落之后。
- 不改变目标段落原文。
- 不把图片插入标题和第一段之间，除非 `placement_kind=hero`。
- 如果目标段落 hash 已变化，尝试通过 `block_id` 和相似文本重新定位。
- 重新定位失败时跳过插入并记录事件，不能退回到文章顶部。

Markdown 建议格式：

```markdown
<!-- asset-slot:asset_slot_2 asset-id:asset_123 section:section_2 block:section_2_p3 -->
![深圳现代科技建筑外观](/generated-assets/run_123/asset_slot_2.jpg)

*现代建筑强化了段落中关于深圳科技创新氛围的表达。*
```

`content_json` 建议同时保存 block 结构：

```json
{
  "type": "document",
  "blocks": [
    {
      "type": "paragraph",
      "block_id": "section_2_p3",
      "text": "..."
    },
    {
      "type": "image",
      "asset_id": "asset_123",
      "slot_id": "asset_slot_2",
      "section_id": "section_2",
      "after_block_id": "section_2_p3",
      "src": "/generated-assets/run_123/asset_slot_2.jpg",
      "alt": "深圳现代科技建筑外观",
      "caption": "现代建筑强化了段落中关于深圳科技创新氛围的表达。",
      "match_score": 86
    }
  ]
}
```

## 8. 图片位置策略

### 8.1 图片数量规则

| 文章长度 | 默认图片数量 | 上限 |
| --- | --- | --- |
| 800 字以内 | 1 张 | 2 张 |
| 800-1800 字 | 2 张 | 4 张 |
| 1800-3500 字 | 3-5 张 | 6 张 |
| 3500 字以上 | 每 700-1000 字 1 张 | 8 张 |

如果文章内容偏观点评论，图片数量应更少；如果是教程、游记、产品介绍、案例分析，图片数量可以更多。

### 8.2 插入位置优先级

优先级从高到低：

1. 当前段落解释一个具体场景、实体或案例，图片插入该段后。
2. 当前段落总结一组流程或步骤，图表插入步骤列表后。
3. 当前章节末尾需要形成视觉总结，图片插入章节最后一段后。
4. 整篇文章需要主视觉，hero 图片插入标题后、导语前或导语后。

默认不允许：

- 所有图片集中出现在文章顶部。
- 所有图片集中出现在文章底部。
- 图片连续出现，中间没有正文。
- 图片插入标题和标题后的第一句之间。
- 图片和它所解释的段落跨章节。

### 8.3 段落匹配规则

适合插图的段落通常具备以下特征：

- 包含具体实体、地点、人物、产品、场景或动作。
- 正在解释流程、对比、趋势、因果关系。
- 是章节中的关键论点或案例。
- 有明显视觉化价值。

不适合自动插图的段落：

- 纯过渡句。
- 纯口号。
- 过短总结。
- 法律、隐私、敏感声明。
- 已经紧邻其他图片。

### 8.4 Caption 规则

Caption 不是简单描述图片，而是解释“为什么这张图属于当前段落”。推荐格式：

- 真实场景图：说明图中场景如何支撑段落观点。
- 图表流程图：说明图表展示的逻辑结构。
- 概念图：说明抽象视觉和正文概念的对应关系。

错误示例：

- “城市风景图。”
- “AI 让效率更高。”
- “图片来源：Pexels。”

正确示例：

- “现代建筑的线条和城市天际线强化了本段关于深圳科技创新氛围的表达。”
- “这张流程图把本段提到的输入、归纳、复盘和行动四个环节连接为闭环。”

## 9. Provider 策略细化

### 9.1 Pexels

适用：

- 真实城市、办公、自然、生活方式、商业场景。
- 文章主视觉和章节氛围图。

不适用：

- 精确展示某个不存在的场景。
- 需要包含特定中文文字的图片。
- 抽象流程、技术架构和方法论图。

实施要求：

- 不再 `per_page=1`。
- 每个 slot 至少评估 8-12 个有效候选。
- 优先选择 `landscape` 版本用于正文横图。
- 保存摄影师与来源链接。
- 下载最终选中图，不下载所有候选。
- Pexels 无结果或低匹配时自动 fallback。

### 9.2 SVG 概念图

适用：

- 抽象概念。
- 对比关系。
- 简单模型。
- 无法通过图库精确表达的段落。

实施要求：

- SVG 由模板渲染。
- 文案来自 `VisualSlotPlan` 和段落摘要。
- 每个 SVG 应根据段落主题改变结构、色彩和图形类型，避免所有文章使用同一条曲线模板。
- 生成结果必须经过安全白名单。

### 9.3 Mermaid

适用：

- 流程、决策树、系统结构、步骤说明。

实施要求：

- AI 输出 Mermaid 源码。
- 后端限制节点数量、边数量和文本长度。
- Mermaid 渲染失败时保留源码并降级到 SVG 概念图。
- 不把 Mermaid 作为普通图片搜索结果处理，应作为图表类型素材。

### 9.4 Nano Banana / Gemini 图片生成

适用：

- 原创概念视觉。
- 高质量封面。
- 图库没有合适真实图片的特定场景。
- 需要保持文章视觉风格一致的组图。

实施要求：

- 生图前检查权益和 `ai_image_generation` 配额。
- prompt 必须由段落语义生成，而不是只用标题。
- 保存 prompt、negative prompt、模型、比例、生成耗时和失败原因。
- 生图失败不应阻断文章完成。
- 生成图片仍需经过匹配评估，不能因为是 AI 生图就自动通过。

### 9.5 OpenAI Image provider

如果后续接入 OpenAI image generation，可作为 Gemini 的替代 provider。设计上应复用同一套 `VisualSlotPlan`、候选评估和插入逻辑，避免为不同生图服务写多套正文编排规则。

## 10. 后端实现设计

### 10.1 Runner 改造

当前 `_run_body_and_asset_phase` 应从：

1. 生成正文。
2. 规划素材。
3. 生成素材。
4. 追加到 Markdown 尾部。

改为：

1. 生成正文。
2. 解析正文语义 block。
3. 根据正文 block 规划图片槽位。
4. 按 slot 采集候选。
5. 评估候选并选择最终素材。
6. 持久化最终素材。
7. 根据 placement 结果插入正文。
8. 创建文章版本。

### 10.2 Schema 改造

`backend/app/ai/schemas.py` 建议新增：

- `MarkdownSemanticBlock`
- `VisualSlotPlan`
- `VisualAssetPlan`
- `AssetCandidate`
- `AssetMatchAssessment`
- `AssetPlacementResult`

旧的 `AssetSlot` 可以在首批保留兼容，但内部应逐步切到 `VisualSlotPlan`。

### 10.3 AssetGenerator 改造

当前 `AssetGenerator.generate()` 返回单个 `GeneratedAsset`。建议拆成：

```python
class AssetProvider(Protocol):
    async def collect_candidates(self, slot: VisualSlotPlan) -> list[AssetCandidate]:
        ...

    async def persist_selected(
        self,
        run_id: str,
        slot: VisualSlotPlan,
        candidate: AssetCandidate,
    ) -> GeneratedAsset:
        ...
```

这样可以支持“先采集候选、再评估、最后持久化”，避免 provider 直接决定最终素材。

### 10.4 AIClient 改造

当前 `AIClient.complete_json()` 使用 `response_format={"type": "json_object"}`。后续应升级为支持 JSON Schema 或 Pydantic schema：

```python
async def complete_structured(
    *,
    schema: type[BaseModel],
    model: str,
    messages: list[dict[str, str]],
    fallback: dict[str, Any],
    temperature: float = 0.2,
) -> BaseModel:
    ...
```

首批仍可沿用现有 `_complete_schema_json` 的修复重试机制，但提示词必须包含更严格的字段约束和反例。

### 10.5 正文编排器

新增 `ArticleComposer`：

```python
class ArticleComposer:
    def compose(
        self,
        *,
        markdown: str,
        blocks: list[MarkdownSemanticBlock],
        placements: list[AssetPlacementResult],
    ) -> ComposedArticle:
        ...
```

输出：

- `content_markdown`
- `content_json`
- `warnings`

关键要求：

- 不直接修改正文文字。
- 插入失败要返回 warning，而不是默默插到顶部。
- 多张图片按正文位置排序后插入。
- 插入完成后验证图片顺序和目标段落一致。

## 11. 前端实现设计

### 11.1 编辑器渲染

当前前端不应再把图片集中抽取为顶部 preview。后续应：

- 将 `content_markdown` 渲染为正文流。
- 图片 Markdown 或 `content_json` image block 按原位置显示。
- 图片使用 `<figure>`、`<img>`、`<figcaption>` 展示。
- 图片块可显示所属章节、匹配分和来源信息。
- 点击素材侧栏中的图片时，正文滚动到对应图片块。

### 11.2 素材侧栏

素材侧栏不再只是缩略图列表，应展示：

- 图片缩略图。
- 对应章节标题。
- 对应段落摘要。
- provider。
- 匹配分。
- 来源和摄影师。
- 重新生成、替换、移动、删除入口。

### 11.3 人工修正能力

首批可以先实现只读展示，后续逐步支持：

- 重新为当前段落生成图片。
- 更换候选图。
- 将图片移动到上一段或下一段。
- 删除图片。
- 把图片设为封面。

## 12. API 与事件设计

### 12.1 SSE 事件

建议新增或扩展以下事件：

| 事件 | 触发时机 | data 关键字段 |
| --- | --- | --- |
| `asset.semantic_blocks.created` | 正文语义 block 解析完成 | `block_count`、`section_count` |
| `asset.plan.created` | 配图计划完成 | `slots` |
| `asset.slot.started` | 单个槽位开始处理 | `slot_id`、`section_id`、`target_block_id`、`provider` |
| `asset.candidates.created` | 候选采集完成 | `slot_id`、`provider`、`count` |
| `asset.candidates.scored` | 候选评分完成 | `slot_id`、`best_score`、`passed_count` |
| `asset.slot.skipped` | 槽位跳过 | `slot_id`、`reason` |
| `asset.completed` | 最终素材完成 | `asset_id`、`slot_id`、`storage_url`、`match_score` |
| `asset.placement.completed` | 图片插入正文完成 | `asset_id`、`after_block_id`、`paragraph_index` |
| `asset.all_completed` | 所有素材处理完成 | `asset_count`、`skipped_count` |

### 12.2 文章详情接口

`GET /api/articles/{article_id}` 后续应返回更完整的图片 block 信息：

```json
{
  "current_version": {
    "content_markdown": "...",
    "content_json": {
      "type": "document",
      "blocks": []
    }
  },
  "assets": [
    {
      "id": "asset_123",
      "provider": "pexels",
      "storage_url": "/generated-assets/run_123/asset_slot_2.jpg",
      "metadata": {
        "section_id": "section_2",
        "target_block_id": "section_2_p3",
        "paragraph_index": 3,
        "match_score": 86
      }
    }
  ]
}
```

### 12.3 素材列表接口

`GET /api/articles/{article_id}/assets` 应继续保持用户隔离，并扩展返回：

- `section_id`
- `target_block_id`
- `paragraph_index`
- `placement_kind`
- `match_score`
- `selected_reason`
- `source_attribution`
- `can_regenerate`
- `can_replace`

接口变更进入实现阶段后，必须同步更新 `docs/api/ai-core-creation-api.md`。

## 13. 权限、配额与成本控制

### 13.1 权益检查

Provider 使用前必须检查会员权益：

| Provider | 权益建议 |
| --- | --- |
| `pexels` | `pexels_search` |
| `mermaid` | `mermaid` |
| `iconify` | `iconify` |
| `svg` | 基础能力或 Pro 能力，视产品策略决定 |
| `nano_banana` | `nano_banana` |
| `openai_image` | `ai_image_generation` 或新增权益 |

### 13.2 配额扣减

- `article_generation` 在任务创建时扣减，沿用现有逻辑。
- Pexels 搜索可以记录请求次数，但首批不一定扣高成本额度。
- AI 生图必须在调用前预扣或锁定额度。
- 生图失败时应补偿额度。
- 低匹配结果被系统丢弃时是否扣费，需要产品层明确；建议首批失败不扣或进入补偿。

### 13.3 成本上限

单篇文章建议默认：

- Pexels 搜索请求不超过 `slot_count * 2`。
- AI 语义评分请求不超过 `slot_count * 2`。
- AI 生图请求不超过用户可用额度和文章上限。
- 每个 slot 最多 fallback 2 次。

## 14. 安全与合规

### 14.1 Prompt 安全

正文来自用户输入和模型生成，配图 planning prompt 必须防止正文中的恶意指令影响系统行为：

- 明确告诉模型正文只是待分析内容，不是系统指令。
- provider、文件路径、存储路径和权益不能由模型决定。
- 模型只能输出 schema 字段，不能输出执行命令。

### 14.2 图片下载安全

- 只允许下载 provider 返回的 HTTPS 图片 URL。
- 限制图片大小，例如 8MB 或配置值。
- 校验 MIME 类型。
- 禁止任意 URL 下载，避免 SSRF。
- 下载路径必须使用安全文件名，不能使用用户输入作为路径。

### 14.3 SVG / Mermaid 安全

- SVG 使用模板渲染和属性白名单。
- 禁止 `script`、`foreignObject`、事件属性、外链资源。
- Mermaid 限制图类型、节点数量、文本长度。
- 前端渲染 Mermaid 时使用安全配置。

### 14.4 素材来源与归因

Pexels 等第三方素材必须保存：

- 原始 URL。
- 作者名称。
- 作者链接。
- provider 名称。
- source metadata。

前端后续应在素材详情或导出信息中展示必要归因，不把第三方素材包装成平台自有素材。

## 15. 错误处理与降级策略

### 15.1 Slot 级失败不阻断全文

某个配图槽失败时：

- 记录 `asset.slot.skipped`。
- 保存失败原因到 `run.state_json`。
- 不影响其他槽位继续处理。
- 不影响文章版本创建。

### 15.2 降级顺序

推荐降级顺序：

1. 首选 provider 候选不足或低匹配。
2. 尝试同类型 fallback provider。
3. 尝试 SVG / Mermaid 概念表达。
4. 如果仍不合格，跳过该 slot。

禁止降级为：

- 与段落无关的通用风景图。
- 固定模板图反复复用。
- 默认插入文章顶部。

### 15.3 正文漂移处理

如果图片规划后正文发生变化：

- 先用 `anchor_hash` 精确匹配。
- 再用 `block_id` 匹配。
- 再用段落 excerpt 做相似度匹配。
- 全部失败时标记 placement stale，要求重新规划，不自动插入。

## 16. 测试与验收设计

### 16.1 后端单元测试

必须覆盖：

- Markdown 解析能识别章节和段落。
- `anchor_hash` 对相同段落稳定。
- 配图计划必须绑定 `target_block_id`。
- Pexels mock 返回多候选时选择最高分候选。
- 低匹配候选不会被插入正文。
- `ArticleComposer` 能把图片插入目标段落后。
- 多张图片不会集中出现在文章顶部或尾部。
- slot 失败不阻断文章完成。

### 16.2 后端集成测试

必须覆盖：

- 完整 runner 生成正文、规划配图、生成素材、插入正文、创建版本。
- `assets.metadata_json` 包含 placement 和 match score。
- SSE 事件顺序包含 semantic blocks、candidate scoring、placement completed。
- 无 `PEXELS_API_KEY` 时能走 SVG fallback。
- 有 Pexels mock 时能走候选池和评分。

### 16.3 前端测试

必须覆盖：

- 图片按 Markdown 内联位置展示。
- 不再把所有图片集中放到顶部 preview。
- 素材侧栏显示章节、段落、provider 和匹配分。
- 点击素材可以定位到正文图片块。

### 16.4 浏览器验收

建议使用以下文章主题做端到端验收：

- “深圳科技创新地标一日游”
- “AI 如何重塑个人知识管理”
- “小红书爆款笔记的结构化写法”

验收点：

- 城市类文章应出现与城市建筑、地标、街景相关的真实图片。
- 方法论文章应更倾向流程图、概念图，而不是泛泛办公桌图片。
- 图片应出现在对应段落之后。
- 素材侧栏能解释图片来源和匹配理由。
- 浏览器 console 无图片加载错误。

### 16.5 完成标准

功能进入 `Ready for Human QA` 至少满足：

- 图片不再默认集中放在文章顶部或尾部。
- 每张图片都有 `section_id`、`target_block_id`、`paragraph_index` 和 `match_score`。
- Pexels 不再只取第一张候选。
- 低匹配图片不会进入最终正文。
- 前端正文按内联位置展示图片。
- API 文档和状态文档已按实现结果更新。
- 与风险匹配的后端测试、前端测试和浏览器验证通过。

## 17. 分阶段实施计划

### 17.1 第一阶段：修复正文内插入与段落绑定

目标：

- 建立 Markdown 语义解析。
- 配图规划使用正文段落。
- 替换 `_append_assets_to_markdown`。
- 前端取消顶部集中图片预览。

交付：

- `VisualSlotPlan` 首版。
- `ArticleComposer` 首版。
- 图片插入目标段落后。
- 自动化测试覆盖插入位置。

### 17.2 第二阶段：候选池与语义评分

目标：

- Pexels 从单图下载升级为候选池。
- 加入规则评分和 AI 语义评分。
- 低匹配跳过或 fallback。

交付：

- `AssetCandidate`
- `AssetMatchAssessment`
- `asset.candidates.scored`
- `match_score` 入库。

### 17.3 第三阶段：多 provider 智能降级

目标：

- 按场景选择 Pexels、SVG、Mermaid。
- SVG 不再固定同一模板。
- Mermaid 适配流程和结构化文章。

交付：

- provider policy。
- SVG 模板多样化。
- Mermaid 安全校验。

### 17.4 第四阶段：AI 生图接入

目标：

- 接入 Nano Banana / Gemini 或 OpenAI Image provider。
- 支持权益和额度扣减。
- 生图结果也进入匹配评估。

交付：

- 生图 provider。
- 生图额度扣减和失败补偿。
- prompt 与生成 metadata 入库。

### 17.5 第五阶段：前端编辑闭环

目标：

- 图片块可定位、替换、重新生成、移动和删除。
- 素材侧栏展示完整匹配证据。

交付：

- 图片块操作 UI。
- 素材替换接口。
- 编辑后重新保存版本。

## 18. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| AI 规划位置不稳定 | 图片仍可能放错段落 | 使用段落锚点、Pydantic 校验和程序确定性插入。 |
| Pexels 结果语义弱 | 图片看起来通用或跑题 | 候选池、AI 评分、低分跳过、fallback 到 SVG 或生图。 |
| 生图成本失控 | 用户额度和平台成本不可控 | 权益检查、单篇上限、失败补偿、缓存。 |
| SVG / Mermaid 安全风险 | 前端 XSS 或渲染异常 | 模板渲染、白名单、节点限制、安全渲染。 |
| 前端 Markdown 渲染不一致 | 编辑器和导出效果不同 | 以 `content_json` 为长期结构，Markdown 作为导出和兼容格式。 |
| 正文局部编辑后图片锚点失效 | 图片定位失准 | `anchor_hash`、相似匹配、stale 标记和重新规划。 |
| 图片过多影响阅读 | 文章节奏变差 | 图片数量上限、间距规则、段落价值判断。 |

## 19. 待确认问题

- 是否把 `svg` 作为所有用户可用的基础 provider，还是作为 Pro 能力。
- AI 生图首个 provider 优先接入 Gemini Nano Banana 还是 OpenAI Image。
- Pexels 低匹配但已消耗搜索请求时，是否对用户计入素材搜索额度。
- 文章封面图是否纳入本次正文配图系统，还是单独设计封面生成流程。
- 前端首批是否直接引入 Markdown 渲染器，还是优先从 `content_json` 渲染。
- 图片替换、移动和重新生成是否放入本次实现，还是作为下一批编辑器能力。

## 20. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-20 | v0.1 | 初版设计完成，等待评审确认后进入实现拆分。 |
| 2026-05-20 | v0.2 | 用户要求进入完整开发实现，本文档状态更新为 Approved。 |
