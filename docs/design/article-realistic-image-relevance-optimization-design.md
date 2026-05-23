# 文章真实图片相关性优化设计方案

## 文档状态

- 状态：Review
- 适用项目：AI 图文创作平台
- 适用范围：文章创作配图规划、真实图库检索、AI 生图、SVG fallback 限制、图片语义匹配、视觉复核、素材质量观测和前端质量展示
- 创建日期：2026-05-23
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-23 | Review | 根据当前项目配图问题、已有素材编排架构、联网调研和 Context7 文档查询结果，形成正式设计方案。重点解决生成图片与文章内容无关、SVG 过多、真实图片不足、文章视觉廉价感强的问题。 |

## 1. 背景与问题

### 1.1 背景

当前项目已经具备较完整的文章生成和多来源配图链路。现有主链路包括：

```text
ArticleCreationRunner
-> VisualAssetOrchestrator
-> ImageServiceStrategy
-> ImageSearchService provider
-> AssetSelector
-> VisualQualityGate / VisionQualityGate
-> AssetStorageService
-> ArticleVersion / Asset metadata
```

项目已经支持 Pexels、Unsplash、Pixabay、Openverse、Nano Banana、OpenAI Images、Mermaid、Iconify、表情包来源和 SVG 概念图等 provider，并且已有素材策略、fallback chain、素材入库、SSE 事件、素材侧栏和质量门基础。

但是从实际文章效果看，生成图片仍然经常出现以下问题：

- 图片与文章段落关系弱，无法解释为什么出现在当前段落附近。
- 大量图片是 SVG 概念图、图标卡片或结构化示意图，缺少真实质感。
- 某些文章明明需要真实照片、真实场景或原创位图，却被低成本 SVG fallback 覆盖。
- 真实图库候选主要依赖 metadata、alt、query 等文本信息评分，没有真正识别图片内容。
- provider 缺少配置、额度不足、候选低匹配或下载失败时，系统倾向于“强行补一张 SVG”，导致文章显得廉价。

本设计目标不是废弃现有多 provider 架构，而是在现有架构上增加“真实优先、语义约束、视觉复核、SVG 受限 fallback”的质量策略。

### 1.2 当前项目事实

当前代码中已经存在以下基础能力：

- `VisualAssetOrchestrator` 负责串联 slot、provider 决策、候选采集、评分、质量门、存储和事件。
- `ImageServiceStrategy` 已能根据 `visual_type`、`provider_preference`、权益、额度和配置生成 fallback chain。
- `AssetSelector` 已能对候选做语义、质量、位置适配、来源可靠性和重复惩罚评分。
- `VisualQualityGate` 已能检查授权、安全标签、重复来源和部分实体约束。
- `VisionQualityGate` 已经有独立接口和事件，但当前主要依赖候选文本 metadata，并未真正读取图片像素或使用视觉模型。
- `AssetStrategyPanel` 已能展示 provider、来源、fallback 链、匹配分、段落位置和选择原因。

这些基础说明本次优化不需要重建素材系统，而应收敛在以下层：

- 配图规划 schema 和 prompt。
- provider 决策与 fallback 规则。
- 候选评分与真实视觉复核。
- SVG 使用资格约束。
- 质量 metadata、事件和前端展示。

### 1.3 核心根因

#### 1.3.1 默认 provider 过于容易落到 SVG

当用户没有显式选择图片来源，或真实图库 provider 缺少 key、额度不足、候选失败时，系统容易使用 `svg` 兜底。SVG 在工程上稳定、低成本、可控，但视觉上不适合承担大多数真实文章配图。

#### 1.3.2 结构化图被评分系统天然放行

当前候选评分对 `svg`、`mermaid`、`iconify`、`nano_banana`、`openai_image` 等系统生成来源默认给较高语义分。这对保证流程可用有帮助，但会掩盖 SVG 与具体文章内容关系弱的问题。

#### 1.3.3 真实图片没有真正的视觉理解

当前 `VisionQualityGate` 主要从候选标题、alt、query、tags、URL 和 metadata 推断是否匹配。真实图库的 alt 或 description 经常过短、泛化或不准确，因此不能证明图片真的包含文章要求的主体、场景和叙事角色。

#### 1.3.4 中文文章语义与英文图库搜索之间存在损耗

Pexels、Unsplash、Pixabay 等图库搜索更适合短英文实体、场景词和风格词。直接用中文段落摘要或泛化标题搜索，容易得到“看起来专业但无关”的通用图库图。

#### 1.3.5 “错图比缺图更糟”的原则没有被严格执行

当前系统倾向于保证每个 slot 都尽量产出素材。对于高质量文章，错误图片会显著降低信任感；当候选低相关时，应该允许跳过该 slot，而不是强行插入低质 fallback。

## 2. 设计目标

### 2.1 核心目标

- 真实照片、真实场景和高质量位图优先，减少无意义 SVG 在正文中的占比。
- 图片必须能解释其与目标段落、文章主题和叙事角色的关系。
- 真实图片必须通过视觉复核，而不是只依赖图库 metadata。
- SVG 只用于流程、概念模型、清单卡、对比框架、图解等适合结构化表达的场景。
- 当没有足够相关的图片时，系统应跳过图片，而不是强行生成廉价图。
- provider fallback 必须区分“真实图缺失”“实体不匹配”“授权不合规”“视觉质量低”“成本或额度不足”等原因。
- 前端应向用户展示图片质量证据，帮助用户快速判断、替换或重新生成。

### 2.2 质量目标

- 相关性：每张图片必须绑定目标段落和视觉意图，并保留匹配证据。
- 真实感：普通文章默认优先真实图库或 AI 生成位图，降低 SVG 比例。
- 可追踪：metadata 能还原 provider 决策、候选评分、视觉复核、fallback 原因和跳过原因。
- 可配置：不同会员、文章类型、风险等级和 `visual_type` 可以使用不同 fallback policy。
- 可验证：通过单元测试、集成测试和样例文章验收 SVG 占比、真实图命中率和低相关跳过逻辑。

### 2.3 非目标

本设计不在首批实现以下能力：

- 自建图片向量库或大规模图库搜索引擎。
- 自动购买 Adobe Stock、Shutterstock、Getty 等商业图库授权。
- 完整法律版权审查平台。
- 编辑器内复杂图片局部重绘、扩图、擦除和多轮修图。
- 对所有历史文章执行批量重配图。

## 3. 外部依据与技术假设

### 3.1 Pexels API

Pexels Search API 支持 `query`、`orientation`、`locale`、`page`、`per_page` 等参数，适合通过多查询、多候选和二次评分提升真实图库命中率。Pexels 也要求应用提供指向 Pexels 的链接，鼓励署名摄影师，并存在 rate limit 约束。

参考：

- https://www.pexels.com/api/documentation/

### 3.2 Unsplash API

Unsplash API 支持图片搜索、内容过滤、动态尺寸 URL、BlurHash 和下载追踪。其重要约束包括：

- 初始应用通常处于 demo mode，生产需要申请更高 rate limit。
- 应用需要正确展示摄影师和 Unsplash 署名。
- 最终使用下载行为时需要触发 `download_location`。
- 返回图片 URL 中的 `ixid` 参数需要保留，以满足统计和合规要求。
- `content_filter=high` 不能保证过滤所有不适合内容。

参考：

- https://unsplash.com/documentation
- https://help.unsplash.com/articles/2511245-unsplash-api-guidelines

### 3.3 Openverse API

Openverse 聚合开放授权和公有领域媒体，适合历史、教育、科学、公共资料和知识型文章。设计上必须保留作品 license、creator、source、foreign landing URL 和 attribution text，并把 license 视为“需保留证据的授权信息”，不能当作最终法律结论。

参考：

- https://docs.openverse.org/

### 3.4 OpenAI Images

Context7 查询到 OpenAI Images 当前支持通过 Image API 或 Responses API 生成和编辑图片，可配置模型、输出格式、质量、尺寸、压缩、透明背景和 moderation 等参数。项目中的 `openai_image` provider 应作为通用 OpenAI 图片能力，而不是绑定某个旧模型名。

参考：

- https://developers.openai.com/api/docs/guides/image-generation

### 3.5 Gemini / Nano Banana

Gemini 图片生成能力可基于文本、图片或组合输入生成和编辑图片，适合原创封面、概念视觉、统一风格插画和图库无结果的高质量位图 fallback。生成图片需要记录模型、prompt、输出格式、安全策略和水印说明。

参考：

- https://ai.google.dev/gemini-api/docs/image-generation

## 4. 总体设计原则

### 4.1 真实优先

当文章段落描述真实人物、地点、产品、行业场景、案例现场、生活经验或新闻事件时，应优先使用真实图库或高质量 AI 位图。SVG 不能作为这类段落的默认 fallback。

### 4.2 段落语义优先

图片规划必须基于正文 semantic block，而不是只基于标题、大纲或文章主题。每个配图 slot 都必须绑定：

- `section_id`
- `target_block_id`
- `paragraph_index`
- `anchor_hash`
- `paragraph_excerpt`
- `visual_intent`
- `image_role`

### 4.3 错图不如缺图

当所有候选都无法通过语义评分、授权检查或视觉复核时，系统应该跳过该 slot，并在 metadata 与事件中记录原因。禁止为了填满图片数量强行插入低相关 SVG。

### 4.4 SVG 需要使用资格

SVG 不是默认兜底图，而是一种特定表达形式。只有当 slot 的 `visual_type`、`image_role` 和段落内容证明适合结构化表达时，才允许使用 SVG。

### 4.5 视觉复核必须看真实图片

真实图库和 AI 生图最终入库前，必须进行视觉复核。复核可以由 vision 模型完成，也可以先通过可替换接口支持 mock。复核结果必须结构化写入 `assets.metadata_json.quality_gate.vision`。

### 4.6 策略可配置但默认要高质量

配置能力保留给运营和不同会员策略，但默认配置必须体现产品质量：真实图优先、SVG 受限、低相关跳过。

## 5. 目标架构

### 5.1 架构总览

```mermaid
flowchart TD
    Body["正文生成完成\nBodyResult / Markdown blocks"] --> Planner["配图规划 Agent\nVisualSlotPlan"]
    Planner --> RoleGate["图片角色判定\nimage_role / concreteness / entities"]
    RoleGate --> Strategy["Provider 策略\n真实优先 / SVG 资格 / 成本额度"]
    Strategy --> Stock["图库候选\nPexels / Unsplash / Pixabay / Openverse"]
    Strategy --> AIImage["AI 位图\nOpenAI Images / Nano Banana"]
    Strategy --> Diagram["结构化图\nMermaid / SVG / Iconify"]
    Stock --> Selector["候选初筛\n文本语义 / 授权 / 尺寸 / 去重"]
    AIImage --> Selector
    Diagram --> Selector
    Selector --> Vision["真实视觉复核\n主体 / 场景 / 水印 / 泛图库风险"]
    Vision --> QualityDecision["质量决策\naccept / try_next / fallback / skip"]
    QualityDecision --> Storage["最终素材入库\nAssetStorageService"]
    QualityDecision --> Skip["跳过低相关 slot\n记录原因"]
    Storage --> Metadata["Asset metadata\n质量证据 / fallback 轨迹"]
    Metadata --> Frontend["编辑器和素材面板\n展示质量证据"]
```

### 5.2 模块职责

| 模块 | 建议位置 | 主要职责 |
| --- | --- | --- |
| 配图规划增强 | `backend/app/workflows/article_creation/runner.py`、`backend/app/ai/schemas.py` | 生成更明确的图片角色、实体约束、双语搜索词和 SVG 使用资格。 |
| Provider 策略增强 | `backend/app/services/images/strategy.py` | 引入真实优先默认链、SVG eligibility、skip slot 和更细 fallback reason。 |
| 候选评分增强 | `backend/app/services/asset_selection.py` | 降低结构化图默认高分，增加泛图库惩罚、实体覆盖率和真实图片最低阈值。 |
| 视觉复核服务 | `backend/app/services/images/quality.py` 或新增 `vision_review.py` | 对真实图片和 AI 生图做视觉理解，输出结构化质量结果。 |
| Provider 增强 | `backend/app/services/images/providers.py` | 支持多查询、多候选、授权 metadata、下载追踪和更完整源信息。 |
| 素材编排 | `backend/app/services/images/orchestrator.py` | 支持候选失败后尝试下一个候选、下一个 provider 或跳过 slot。 |
| 前端质量展示 | `frontend/src/components/AssetStrategyPanel.vue` | 展示真实视觉复核、fallback 轨迹、跳过原因和低相关风险。 |

## 6. 核心数据结构调整

### 6.1 `VisualSlotPlan` 增强

建议在现有 `VisualSlotPlan` 上新增或强化以下字段：

```python
class VisualSlotPlan(BaseModel):
    image_role: Literal[
        "hero_cover",
        "real_scene",
        "entity_photo",
        "process_diagram",
        "concept_model",
        "data_chart",
        "icon_card",
        "mood_visual",
        "humor_meme",
    ]
    concreteness_level: Literal["specific_entity", "specific_scene", "abstract_concept"]
    acceptable_asset_kinds: list[Literal["photo", "generated_bitmap", "diagram", "svg", "icon"]]
    must_include_entities: list[str]
    must_include_concepts: list[str]
    forbidden_generic_terms: list[str]
    search_queries_zh: list[str]
    search_queries_en: list[str]
    svg_allowed: bool
    svg_allowed_reason: str | None
    skip_if_low_relevance: bool
```

字段原则：

- `specific_entity`：必须优先真实图或 AI 位图，SVG 默认禁止。
- `specific_scene`：优先真实图库，图库失败后可 AI 生图，SVG 默认禁止。
- `abstract_concept`：可使用 AI 位图、Mermaid、SVG，但仍需解释图与段落的关系。
- `svg_allowed=false` 时，即使 fallback chain 包含 `svg`，策略层也不能使用。

### 6.2 `AssetCandidate` metadata 增强

候选素材需要保留更完整的可解释信息：

```python
raw_metadata = {
    "query": "...",
    "query_language": "en",
    "query_role": "exact_entity_query",
    "source_provider": "pexels",
    "provider_photo_id": "...",
    "license_policy": "...",
    "attribution_text": "...",
    "download_tracking_required": true,
    "generic_stock_risk": "low|medium|high",
    "candidate_rank_from_provider": 3
}
```

### 6.3 视觉复核结果

建议扩展 `VisionQualityResult`：

```python
class VisionQualityResult(BaseModel):
    passed: bool
    score: int
    visible_subjects: list[str]
    visible_scene: str
    matched_entities: list[str]
    missing_entities: list[str]
    forbidden_elements: list[str]
    story_role_match: bool
    generic_stock_risk: Literal["low", "medium", "high"]
    watermark_or_text_risk: Literal["low", "medium", "high"]
    license_display_required: bool
    reasons: list[str]
    action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]
```

真实图片和 AI 生图必须写入该结果。SVG、Mermaid、Iconify 可走轻量检查，但不能无条件以高分通过；必须校验 `svg_allowed` 和 `visual_type`。

### 6.4 跳过 slot metadata

当图片被跳过时，不创建最终 `Asset`，但应在 run state 或事件中记录：

```json
{
  "slot_id": "asset_slot_3",
  "action": "skip_slot",
  "skip_reason": "all_candidates_low_relevance",
  "attempted_providers": ["pexels", "unsplash", "openai_image"],
  "best_failed_score": 48,
  "user_visible_message": "该段落没有找到足够相关的图片，已跳过以避免错图。"
}
```

## 7. Provider 策略设计

### 7.1 默认 fallback 链调整

当前设计建议将默认链从“总能 fallback 到 SVG”调整为“按场景决定是否允许 SVG”。

| 场景 | 默认链 |
| --- | --- |
| `real_photo` / `entity_photo` | `pexels -> unsplash -> pixabay -> openverse -> openai_image -> skip_slot` |
| `real_scene` | `pexels -> unsplash -> pixabay -> openai_image -> nano_banana -> skip_slot` |
| `generated_image` | `openai_image -> nano_banana -> skip_slot` |
| `diagram` | `mermaid -> svg -> skip_slot` |
| `chart` | `mermaid -> svg -> skip_slot` |
| `concept_model` | `openai_image -> mermaid -> svg -> skip_slot` |
| `icon_card` | `iconify -> svg -> skip_slot` |
| `humor_meme` | `local_meme_template -> imgflip -> giphy -> bing_meme -> skip_slot` |

注意：

- `svg` 不再是所有非 meme 场景的无条件追加项。
- `skip_slot` 是明确的策略结果，不是异常。
- 如果用户明确只选择 `svg`，仍需检查 slot 是否 `svg_allowed`。不允许时返回跳过或提示用户调整图片来源。

### 7.2 免费用户和 VIP 用户策略

免费用户：

- 优先使用 `pexels`、`openverse`、`pixabay` 等低成本真实图库。
- 缺少真实图时，只有适合结构化表达的 slot 才允许 `svg`。
- 不应为了省成本把所有正文图都降级为 SVG。

VIP / admin：

- 优先真实图库和高质量 AI 位图。
- 图库低相关时可以升级到 `openai_image` 或 `nano_banana`。
- 可使用更严格的视觉复核和更高的最低真实图占比。

### 7.3 SVG eligibility 规则

允许 SVG 的条件：

- `visual_type` 是 `diagram`、`chart`、`concept_svg`、`icon` 中之一。
- 或 `image_role` 是 `process_diagram`、`concept_model`、`data_chart`、`icon_card`。
- `svg_allowed=true`，且 `svg_allowed_reason` 非空。
- 段落内容确实描述流程、步骤、关系、模型、清单、对比、框架或抽象概念。

禁止 SVG 的条件：

- `image_role` 是 `entity_photo`、`real_scene`、`hero_cover`。
- `concreteness_level` 是 `specific_entity` 或 `specific_scene`。
- `must_include_entities` 包含人物、地点、品牌、产品、动物、建筑、事件等实体。
- 段落需要真实证据、案例现场、产品质感或生活场景。

## 8. 搜索词与候选召回设计

### 8.1 双语查询生成

每个 slot 至少生成三类搜索词：

| 查询类型 | 示例 | 用途 |
| --- | --- | --- |
| `exact_entity_query` | `Tencent Seafront Towers Shenzhen` | 搜索具体地点、品牌、建筑、产品。 |
| `scene_query_en` | `Chinese office team brainstorming product roadmap` | 搜索真实场景和人物活动。 |
| `fallback_concept_query` | `workflow planning desk notebook laptop` | 实体不可得时保留语义相近场景。 |

中文查询可以保留给 Openverse 或后续中文图库，但默认外部图库应优先使用英文短 query。

### 8.2 多查询多候选

每个 provider 应支持：

- 对多个 query 分别请求候选。
- 每个 query 取 `per_page` 级别候选，而不是只取第一张。
- 对候选去重，保留 provider 原始 rank。
- 保留 query 与候选的映射，便于解释最终选择。

### 8.3 泛图库风险惩罚

如果候选包含以下特征，应降低分数：

- 与段落实体无关的通用办公桌、握手、海边、夕阳、抽象屏幕。
- alt 或 description 只有宽泛词，例如 `business`、`technology`、`people`。
- 图片主体无法对应 `must_include_entities` 或 `must_include_concepts`。
- 过度摆拍、明显广告素材、水印或 logo 风险。

## 9. 质量门设计

### 9.1 候选初筛

`AssetSelector` 继续负责轻量评分，但需要调整：

- 不再对 `svg`、`mermaid`、`iconify` 默认给无条件高语义分。
- 真实图必须满足实体覆盖、语义重叠、尺寸和授权基础阈值。
- `generic_stock_risk=high` 的候选默认不能通过，除非没有具体实体要求且视觉意图允许泛场景。
- 评分结果应区分 `try_next_candidate` 和 `fallback_provider`，不能每次只取 `ranked[0]` 后直接换 provider。

### 9.2 真实视觉复核

视觉复核输入：

- 图片预览或下载后的图片内容。
- `paragraph_excerpt`
- `visual_intent`
- `image_role`
- `must_include_entities`
- `must_avoid`
- `caption`
- `alt_text`

视觉复核输出：

- 图片中可见主体和场景。
- 是否包含核心实体。
- 是否存在 forbidden elements。
- 是否符合叙事角色。
- 是否存在水印、文字遮挡、logo 或明显广告感。
- 是否属于泛图库图。
- 建议动作：接受、尝试下一个候选、换 provider、跳过 slot。

### 9.3 最终质量决策

最终决策规则：

- `accept`：候选语义评分、授权、安全和视觉复核均通过。
- `try_next_candidate`：当前候选失败，但同 provider 仍有其他候选可试。
- `fallback_provider`：当前 provider 多个候选都失败，进入下一个 provider。
- `skip_slot`：所有候选失败，或 slot 不允许当前 fallback，跳过图片。

## 10. 前端展示设计

### 10.1 素材侧栏增强

素材侧栏应展示：

- 图片来源 provider 和授权信息。
- 匹配分、视觉复核分和最终质量状态。
- 所属段落、目标 block 和 caption。
- 选择原因和 fallback 轨迹。
- 泛图库风险、水印风险、实体缺失提示。
- 如果 slot 被跳过，展示“已跳过低相关图片”，并提供重新生成入口。

### 10.2 编辑器内联体验

正文图片仍按当前内联位置展示，但建议增加轻量质量标记：

- 质量通过：正常展示。
- 低置信：在素材侧栏提示，不在正文强干扰。
- 跳过 slot：正文不插入占位图，避免破坏文章阅读。

### 10.3 用户可操作项

用户应能执行：

- 换真实图库。
- 使用 AI 生图。
- 改成结构图。
- 删除图片。
- 针对当前段落重新生成。

这些操作仍复用现有素材调整接口，但需要让 provider 策略尊重 `image_role` 和 `svg_allowed`。

## 11. API、配置和文档影响

### 11.1 API 影响

若实现本设计，需要更新 `docs/api/ai-core-creation-api.md`：

- `VisualSlotPlan` 相关字段说明。
- `GET /api/articles/{article_id}/assets` 素材 metadata 新增字段。
- 素材调整接口对 `svg_allowed`、`skip_slot`、视觉复核结果的说明。
- SSE 事件新增或扩展字段。

### 11.2 配置影响

建议新增或调整配置：

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `ASSET_REAL_IMAGE_FIRST_ENABLED` | `true` | 启用真实图片优先策略。 |
| `ASSET_SVG_ELIGIBILITY_ENABLED` | `true` | 启用 SVG 使用资格检查。 |
| `ASSET_SKIP_LOW_RELEVANCE_ENABLED` | `true` | 低相关时允许跳过 slot。 |
| `ASSET_MIN_REAL_IMAGE_RATIO` | `0.6` | 普通文章推荐真实位图最低占比。 |
| `ASSET_VISION_REVIEW_ENABLED` | `true` | 启用真实视觉复核。 |
| `ASSET_GENERIC_STOCK_RISK_BLOCK_THRESHOLD` | `high` | 泛图库风险达到该等级时阻断。 |

### 11.3 事件影响

建议新增或扩展事件：

| 事件 | 说明 |
| --- | --- |
| `asset.slot.role_decided` | 完成图片角色、实体和 SVG eligibility 判定。 |
| `asset.search.queries_created` | 生成双语搜索词和查询类型。 |
| `asset.vision.checked` | 真实视觉复核完成，写入主体、场景、风险和动作。 |
| `asset.slot.skipped` | 因低相关、无授权、实体缺失或 SVG 不适用跳过 slot。 |
| `asset.real_image_ratio.checked` | 文章级真实图占比检查完成。 |

## 12. 实施计划建议

### 12.1 P0：阻止廉价 SVG 默认扩散

- 调整默认 `visual_preference`，避免无输入时只使用 `svg`。
- 在 `ImageServiceStrategy` 增加 `svg_allowed` 检查。
- 引入 `skip_slot` 作为合法 fallback 结果。
- 更新测试覆盖 `real_photo`、`entity_photo` 不应 fallback 到 SVG。

### 12.2 P1：增强规划 schema 和搜索词质量

- 扩展 `VisualSlotPlan` 字段。
- 修改配图规划 prompt，要求生成图片角色、具体实体、英文图库 query 和 SVG eligibility。
- 修改 fallback slot 生成逻辑，避免以用户首选 provider 直接决定视觉类型。
- 增加单元测试覆盖双语 query 和实体约束。

### 12.3 P2：真实视觉复核

- 新增 vision review 抽象接口，支持真实模型和测试 mock。
- 对真实图库和 AI 生图执行视觉复核。
- 将结果写入 `metadata.quality_gate.vision`。
- 支持 `try_next_candidate`，同 provider 多候选失败后再换 provider。

### 12.4 P3：前端质量证据展示

- 在素材策略面板展示视觉复核和跳过原因。
- 对低相关、泛图库风险、授权要求显示明确状态。
- 给用户提供按段落重新生成或改 provider 的入口。

### 12.5 P4：质量指标与回归评估

- 增加样例文章集。
- 统计真实图占比、SVG 占比、跳过 slot 数、低相关阻断数。
- 增加评估脚本或测试固定样例，防止后续回归到“SVG 兜底一切”。

## 13. 测试与验收

### 13.1 单元测试

需要覆盖：

- `ImageServiceStrategy` 对不同 `image_role` 的 fallback chain。
- `svg_allowed=false` 时不会选择 SVG。
- 所有 provider 失败时返回 `skip_slot`。
- 真实图候选低实体覆盖时被拒绝。
- 泛图库风险高时被阻断。
- `VisualSlotPlan` 兼容旧数据或有迁移默认值。

### 13.2 集成测试

需要覆盖：

- 创建一篇真实场景文章，最终至少命中真实图库或 AI 位图。
- 创建一篇流程教程文章，允许 Mermaid / SVG，但必须有明确结构化原因。
- provider key 缺失时，不应生成大量无关 SVG。
- 素材 metadata 包含视觉复核结果、fallback 轨迹和跳过原因。

### 13.3 前端测试

需要覆盖：

- 素材面板展示视觉复核状态。
- 跳过 slot 不在正文中渲染破损图片或占位廉价图。
- 用户能看见图片来源、授权、匹配原因和风险提示。

### 13.4 人工验收样例

建议使用以下文章类型验收：

- 地点/城市类文章：必须优先真实地点或相关真实场景。
- 产品/案例复盘文章：必须避免泛办公图。
- 方法论教程文章：可使用流程图，但 SVG 必须解释具体方法结构。
- 观点评论文章：可使用 AI 概念位图，但不能全篇都是模板化 SVG。

验收标准：

- 普通文章 SVG 占比明显下降。
- 每张图片能说明与段落的关系。
- 没有找到相关图时，系统会跳过，而不是强行插图。
- 用户在素材面板能看懂为什么选这张图。

## 14. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 真实图库 key 未配置 | 免费或本地环境仍可能没有真实图 | 前端和事件明确提示配置缺失；允许跳过，不强行 SVG。 |
| Vision 模型成本增加 | 生成成本和耗时上升 | 只对最终候选或 top N 候选复核；VIP/admin 可用更严格策略。 |
| 真实图召回不足 | 某些中文主题缺少图库素材 | 使用英文实体 query、Openverse 和 AI 生图 fallback。 |
| SVG 被限制后文章图片变少 | 短期观感可能从“错图多”变成“图少” | 产品原则上接受缺图优于错图，并提供手动重新生成入口。 |
| 授权 metadata 复杂 | 前端展示和导出需要处理更多字段 | 统一 attribution schema，并在 API 文档中明确前端类型。 |

## 15. 与已有设计文档的关系

本设计是在以下既有设计基础上的质量增强：

- `docs/design/article-visual-asset-orchestration-design.md`：定义正文语义驱动配图和内联编排。
- `docs/design/article-multi-source-image-service-design.md`：定义多 provider 图片服务抽象。
- `docs/design/article-image-source-fallback-optimization-design.md`：定义多来源和 fallback 配置化。
- `docs/design/article-editorial-intelligence-layer-design.md`：定义 editorial 质量门和 vision 检查方向。

本设计不替代上述文档，而是进一步收敛当前暴露出的实际质量问题：图片不相关、真实感不足和 SVG 过度兜底。

## 16. 待确认问题

- 是否将 `ASSET_MIN_REAL_IMAGE_RATIO` 作为硬性质量门，还是只作为观测指标。
- 免费用户是否允许在图库失败后使用低成本 AI 生图，或必须跳过。
- Vision 复核首批使用 OpenAI、Gemini，还是先通过抽象接口和 mock 完成工程闭环。
- 前端是否需要在创建文章入口增加“真实图片优先”开关，还是默认全局启用。

## 17. 结论

当前图片廉价感的根因不是图片来源数量不足，而是系统过度依赖低成本 SVG fallback，且缺少真正的视觉相关性复核。本设计建议在现有素材编排系统上引入真实图片优先、SVG 使用资格、双语实体搜索、真实视觉复核和低相关跳过机制。

完成后，文章配图将从“能生成图片”升级为“图片能服务正文表达”。这会显著降低无关图和模板 SVG 的比例，提升文章的真实感、可信度和成品质感。
