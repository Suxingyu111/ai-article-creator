# 文章图片来源与降级策略优化设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章配图来源扩展、Provider 策略配置化、独立降级链路、Mermaid 多格式输出、表情包多源检索、图文质量闭环与素材治理
- 创建日期：2026-05-21
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-21 | Review | 根据当前配图优化方案创建正式设计文档，覆盖更多图片来源接入、按配图类型配置 fallback、Mermaid SVG/PNG/PDF 输出、表情包搜索稳定性优化和文章图文质量进一步优化建议。 |
| v0.2 | 2026-05-21 | Approved | 用户明确要求根据当前设计方案开发实现全部优化能力，设计进入执行状态；实现范围覆盖策略配置化、新增 provider、Mermaid 多格式、表情包多源、质量门、前端展示、接口文档和状态文档同步。 |

## 1. 背景与目标

### 1.1 背景

当前项目已经完成多来源智能配图服务的首轮实现。现有主链路为：

```text
ArticleCreationRunner -> VisualAssetOrchestrator -> ImageServiceStrategy -> ImageSearchService provider -> AssetStorageService
```

当前已实现的 provider 包括：

- `pexels`：真实图库图片。
- `nano_banana`：Gemini / Nano Banana AI 生图。
- `mermaid`：流程图、结构图和图表渲染。
- `iconify`：开源图标和语义图标卡片。
- `bing_meme`：基于 Bing Image Search API 的表情包搜索。
- `svg`：受控 SVG 概念图和低风险 fallback。

这套架构已经解决了“只依赖单一图库”“素材不入统一存储”“runner 直接关心 provider 细节”等问题。但随着更多文章类型和配图场景出现，当前系统仍存在几个需要继续优化的方向：

- 图库来源还不够丰富，Pexels 无法覆盖所有真实照片、插画、历史资料和开放版权素材。
- `ImageServiceStrategy` 当前仍以代码内置默认链路为主，不适合每种配图方式自定义不同 fallback。
- Mermaid 当前默认输出 SVG，缺少面向不同发布平台的 PNG/PDF 输出能力。
- 表情包仍依赖单个搜索源，泛搜索质量、版权和 UGC 安全风险更高。
- 当前图片选择主要依赖文本候选评分，还缺少图文最终一致性复核、版权治理、重复控制和格式派生策略。

### 1.2 设计目标

本设计的目标是把现有多来源配图服务升级为更稳定、更可配置、更适合生产长期演进的素材编排系统。

核心目标：

- 接入更多适合当前图文创作产品的图片来源，包括 Unsplash、Pixabay、Openverse、OpenAI Images、GIPHY、Imgflip 和本地精选表情包库。
- 为不同配图类型单独配置 fallback 优先级，避免所有场景共用一条降级链。
- 将 provider 可用性、成本、版权、安全、额度和健康状态纳入统一策略配置。
- Mermaid 图表支持 SVG、PNG、PDF，并按发布场景自动选择输出格式。
- 表情包搜索从单源搜索升级为多源轮询和可控模板生成。
- 继续坚持“候选检索、候选选择、最终持久化”分离，只上传最终选中素材。
- 建立图文质量闭环，让每张图片都能解释来源、版权、选择理由、段落位置和 fallback 过程。

### 1.3 非目标

本设计不在首批实现以下能力：

- 自建大型图片搜索引擎、向量索引或图像版权审查平台。
- 绕过任何第三方 API、图库、搜索引擎或表情包站点的访问限制。
- 自动购买或授权 Adobe Stock、Shutterstock、Getty 等商业图库素材。
- 用户在编辑器内进行高级图片局部重绘、擦除、扩图和多轮修图。
- 把所有候选素材长期保存为平台图库。

## 2. 当前项目事实

### 2.1 已有能力

当前项目已经具备以下基础：

- `VisualAssetOrchestrator` 负责串联配图 slot、策略决策、provider 调用、候选评分、统一存储、事件发布和 `Asset` 入库。
- `ImageSearchService` 抽象接口已经统一 `is_available()`、`collect_candidates()` 和 `generate_payload()`。
- `ImageServiceRegistry` 已经支持 provider 注册和查找。
- `ImageServiceStrategy` 已经能够按 `visual_type`、`provider_preference`、权益、额度和运行配置生成 `fallback_chain`。
- `AssetSelector` 已经支持候选语义评分、质量评分、位置适配评分和重复惩罚。
- `AssetStorageService` 已经支持 `local` 和 `tencent_cos` 两种存储后端。
- `assets.metadata_json` 已经扩展为 `slot`、`strategy`、`candidate`、`provider`、`storage`、`safety` 分层结构。
- 前端素材策略面板已经展示 provider、素材类型、存储后端、来源、fallback 链、段落位置、匹配分和选择理由。

### 2.2 当前主要不足

当前不足集中在策略和来源扩展层：

- `_VISUAL_TYPE_DEFAULTS`、`_COST_TIERS` 和 `_availability_for_provider()` 仍硬编码在 `strategy.py` 中。
- 每种配图方式无法单独定义更细的 fallback 规则，例如 `real_photo` 和 `humor_meme` 的 fallback 逻辑应该完全不同。
- Provider 缺少统一健康度、冷却时间、错误分类和熔断策略。
- 新 provider 接入需要同步修改策略、注册、配置、权益、文档和前端枚举，缺少清晰 checklist。
- Mermaid 输出格式没有纳入 `provider_constraints` 和 storage metadata。
- 表情包搜索没有拆分“模板库”“搜索源”“生成源”“兜底源”。

## 3. 外部依据与技术假设

### 3.1 Unsplash API

Unsplash 官方 API 支持图片搜索、随机图片、动态尺寸裁剪、BlurHash 占位、内容过滤和下载追踪。其关键约束是：

- 初始应用为 demo mode，生产需要申请更高 rate limit。
- API 要求正确署名摄影师和 Unsplash。
- 应用执行类似“下载并用于文章”的行为时，需要触发 `download_location`。
- 官方要求保留返回图片 URL 中的 `ixid` 参数，以便统计和合规。
- 搜索端点支持内容过滤，但不能保证过滤掉所有不适合内容。

参考：

- https://unsplash.com/documentation
- https://help.unsplash.com/articles/2511245-unsplash-api-guidelines

### 3.2 Pixabay API

Pixabay API 支持照片、插画、矢量图和视频搜索，支持语言、方向、分类、颜色、编辑精选、`safesearch`、排序和分页等过滤。

设计假设：

- 适合补充通用图片、插画、矢量素材和轻量封面。
- 文章最终使用时应下载并进入本项目 storage，不依赖长期热链。
- 需要保存 `pageURL`、作者、图片 ID、tags 和尺寸信息。

参考：

- https://pixabay.com/api/docs/
- https://pixabay.com/service/license/

### 3.3 Openverse API

Openverse 聚合大量开放授权和公有领域媒体，适合教育、历史、科学、公共资料和知识型文章。其官方文档说明内容主要来自 Creative Commons 或 public domain，但也提醒开发者需要核验具体作品 license。

设计假设：

- 适合补充 Pexels/Unsplash 无法覆盖的公共知识素材。
- 必须保存 license、creator、source、foreign landing URL 和 attribution text。
- 高风险或商业内容默认只允许 `cc0`、`by` 等允许复用范围更清晰的 license。
- 不能把 Openverse license 字段当作最终法律结论，应保留“待核验”状态。

参考：

- https://docs.openverse.org/
- https://docs.openverse.org/packages/js/api_client/index.html

### 3.4 OpenAI Images

OpenAI 官方 Images 文档提供图片生成和编辑能力，当前文档以 GPT Image 系列为主，并支持生成、编辑、质量、尺寸、输出格式、压缩和内容审查参数。设计上不再把能力命名为单一 `dall_e`，而是使用更通用的 `openai_image` provider，由配置决定具体模型。

设计假设：

- 适合作为原创封面、抽象概念图、统一风格插画和图库无结果时的高质量 fallback。
- 成本高于图库搜索，应纳入 `ai_image_generation` 或独立 `openai_image_generation` 额度。
- 必须记录模型名、prompt、negative prompt、输出尺寸、质量、格式、压缩参数和 moderation 结果。
- 高风险内容、人物肖像、医疗、法律、金融等场景必须使用更严格策略。

参考：

- https://developers.openai.com/api/docs/guides/image-generation

### 3.5 Mermaid CLI

Mermaid CLI 官方 README 和 Context7 查询均确认 `mmdc` 可以将 Mermaid 定义渲染为 SVG、PNG 或 PDF，并支持主题和背景等参数。

设计假设：

- SVG 仍作为 Web 编辑器默认格式。
- PNG 用于不支持 SVG 的发布平台、公众号、邮件和导出图片包。
- PDF 用于打印、下载包或正式报告导出，不直接插入 Markdown 正文。
- 所有渲染格式都必须继承当前的源码长度、超时、临时目录和安全校验。

参考：

- https://github.com/mermaid-js/mermaid-cli

### 3.6 GIPHY、Tenor 与 Imgflip

GIPHY 提供 GIF、sticker、trending、search、random、emoji 等 API，并支持 rating 参数。其缓存要求更严格，需要 revalidate，以保证安全和最新内容。

Tenor 支持搜索、内容过滤、locale 和 share event，但当前 Tenor 文档页面已经出现 API discontinuation 提示，因此不建议作为新主源。

Imgflip 提供热门 meme 模板和 caption 接口，免费能力可获取热门模板和生成基础 meme，高级搜索、GIF caption、无水印和 AI meme 属于 Premium。

设计假设：

- `giphy` 适合动图、sticker 和社交语气，但文章正文默认应转静态首帧或 WebP 派生图。
- `imgflip` 适合经典 meme 模板生成，必须过滤 UGC 风险。
- `tenor` 暂不纳入首批实现主链路。
- 自建 `local_meme_template` 应作为表情包最稳定、最可控的第一优先级来源。

参考：

- https://developers.giphy.com/docs/api/
- https://tenor.com/gifapi/documentation
- https://imgflip.com/api

## 4. 图片来源选型

### 4.1 推荐优先接入来源

| Provider | 类型 | 推荐优先级 | 适合场景 | 主要约束 |
| --- | --- | --- | --- | --- |
| `unsplash` | 真实照片 | P0 | 封面图、城市、自然、生活方式、办公场景 | 署名、`download_location`、`ixid`、rate limit |
| `pixabay` | 照片/插画/矢量 | P0 | 通用照片、插画、矢量图、轻量封面 | 授权条款、下载入库、内容过滤 |
| `openverse` | 开放授权素材 | P0 | 教育、历史、科学、公共资料、知识型内容 | license 核验、署名、来源可信度 |
| `openai_image` | AI 生图 | P0 | 原创封面、抽象概念、统一风格插画、图库无结果兜底 | 成本、内容审查、prompt 治理 |
| `local_meme_template` | 自建精选模板 | P0 | 中文表情包、品牌安全 humor、稳定兜底 | 需要人工维护模板库 |
| `imgflip` | meme 模板/生成 | P1 | 经典 meme 模板、可控加字图 | UGC 过滤、Premium 功能限制 |
| `giphy` | GIF/sticker | P1 | 社交化、轻松、传播感文章 | rating、缓存再验证、动图转静态 |
| `noun_project` | 图标 | P2 | 高质量商业图标、统一风格图标卡片 | OAuth、授权、可能付费 |
| `wikimedia_commons` | 公共媒体 | P2 | 历史、人物、地点、公开资料 | metadata 复杂、license 需核验 |

### 4.2 暂不优先接入来源

| 来源 | 暂缓原因 |
| --- | --- |
| Adobe Stock | 商业授权、下载和支付闭环复杂，适合作为后续企业版能力。 |
| Shutterstock | 授权和下载流程复杂，API 适合已有订阅或商业图库场景。 |
| Getty Images | 授权成本和版权要求较高，不适合作为首批自动配图默认源。 |
| Flickr 独立 API | 可通过 Openverse 间接覆盖，单独接入 license 和下载限制更复杂。 |
| Tenor | 当前文档存在 API discontinuation 提示，不建议作为新主源。 |

## 5. 总体架构设计

### 5.1 目标架构

```mermaid
flowchart TB
    Runner["ArticleCreationRunner"] --> Orchestrator["VisualAssetOrchestrator"]
    Orchestrator --> PlannerInput["VisualSlotPlan"]
    Orchestrator --> PolicyEngine["ImageProviderPolicyEngine"]
    PolicyEngine --> ProviderPolicies["ProviderPolicy 配置"]
    PolicyEngine --> FallbackPolicies["FallbackPolicy 配置"]
    PolicyEngine --> HealthState["ProviderHealthState"]

    PolicyEngine --> Registry["ImageServiceRegistry"]
    Registry --> SearchProviders["图库 Provider\nPexels / Unsplash / Pixabay / Openverse"]
    Registry --> GenProviders["生图 Provider\nNano Banana / OpenAI Image"]
    Registry --> DiagramProviders["图表 Provider\nMermaid / SVG"]
    Registry --> IconProviders["图标 Provider\nIconify / Noun Project"]
    Registry --> MemeProviders["表情包 Provider\nLocal / Imgflip / GIPHY / Bing"]

    Orchestrator --> Selector["AssetSelector\n候选评分 / 去重 / 版权过滤"]
    Orchestrator --> QualityGate["VisualQualityGate\n图文一致性 / 安全复核"]
    Orchestrator --> Storage["AssetStorageService\nLocal / Tencent COS"]
    Storage --> Assets["assets 表和 metadata_json"]
    Orchestrator --> Events["article_run_events\nasset.*"]
```

### 5.2 核心原则

- Provider 只负责某一种来源的候选采集和最终 payload 生成。
- 策略层负责“可以用谁、先用谁、失败后去哪”，不负责具体下载或渲染。
- 评分层负责“候选是否匹配段落和文章”，不负责 provider 调用。
- 质量门负责“最终图片是否足够安全、贴合、可发布”，不负责搜索。
- 存储层只接收最终 payload，不保存全部候选。
- 事件和 metadata 必须能还原策略决策、候选来源、失败原因、版权和安全判断。

## 6. 策略配置化设计

### 6.1 ProviderPolicy

新增 provider 策略配置结构，建议先使用 Pydantic Settings 加 JSON/YAML 字符串配置，后续再升级为数据库配置。

```python
class ProviderPolicy(BaseModel):
    provider: str
    enabled: bool = True
    provider_group: Literal["stock", "generated", "diagram", "icon", "meme", "fallback"]
    asset_types: list[str]
    supported_visual_types: list[str]
    supported_formats: list[str]
    required_configs: list[str] = []
    required_entitlements: list[str] = []
    quota_key: str | None = None
    cost_tier: Literal["free", "low", "medium", "high"]
    risk_tier: Literal["low", "medium", "high"]
    default_timeout_seconds: int
    candidate_limit: int
    min_match_score: int
    license_policy: str
    attribution_required: bool = False
    persist_only_selected: bool = True
    health_cooldown_seconds: int = 300
```

配置示例：

```yaml
providers:
  unsplash:
    enabled: true
    provider_group: stock
    asset_types: [image]
    supported_visual_types: [real_photo]
    supported_formats: [jpg, webp]
    required_configs: [UNSPLASH_ACCESS_KEY]
    required_entitlements: [stock_search]
    quota_key: stock_search
    cost_tier: low
    risk_tier: medium
    default_timeout_seconds: 20
    candidate_limit: 12
    min_match_score: 72
    license_policy: unsplash_api_terms
    attribution_required: true

  openai_image:
    enabled: true
    provider_group: generated
    asset_types: [image]
    supported_visual_types: [generated_image, real_photo, concept_svg]
    supported_formats: [png, webp, jpg]
    required_configs: [OPENAI_API_KEY]
    required_entitlements: [ai_image_generation]
    quota_key: ai_image_generation
    cost_tier: high
    risk_tier: medium
    default_timeout_seconds: 90
    candidate_limit: 1
    min_match_score: 80
    license_policy: generated_by_openai
    attribution_required: false
```

### 6.2 FallbackPolicy

按 `visual_type` 和场景配置独立 fallback 链。

```python
class FallbackPolicy(BaseModel):
    visual_type: str
    chain: list[str]
    high_risk_chain: list[str]
    free_user_chain: list[str]
    premium_user_chain: list[str]
    max_provider_attempts: int
    max_candidate_attempts_per_provider: int
    skip_on_reasons: list[str]
    retry_same_provider_on_reasons: list[str]
```

推荐默认链：

| visual_type | 默认链路 |
| --- | --- |
| `real_photo` | `pexels -> unsplash -> pixabay -> openverse -> openai_image -> svg` |
| `generated_image` | `nano_banana -> openai_image -> svg` |
| `diagram` | `mermaid -> svg -> openai_image` |
| `chart` | `mermaid -> svg` |
| `icon` | `iconify -> noun_project -> svg` |
| `concept_svg` | `svg -> mermaid -> openai_image` |
| `humor_meme` | `local_meme_template -> imgflip -> giphy -> bing_meme -> openai_image` |

高风险场景链路：

| 场景 | 策略 |
| --- | --- |
| 医疗、法律、金融、未成年人、安全事件 | 禁用 `bing_meme`、`giphy`、开放 Web 搜索和 UGC meme。 |
| 人物肖像、公众人物、敏感事件 | 禁用未授权图库和 AI 拟真生成，优先 `svg`、`mermaid`、可核验公共素材。 |
| 商业广告、品牌宣传 | 优先授权明确的图库和 AI 生成图，必须展示 license metadata。 |

### 6.3 FailureAwareFallback

不同失败原因对应不同 fallback 行为。

| 失败原因 | 处理方式 |
| --- | --- |
| `auth_missing` | 跳过 provider，尝试下一个 provider。 |
| `config_missing` | 跳过 provider，记录 `required_config`。 |
| `quota_exhausted` | 跳过 provider，尝试低成本 provider。 |
| `rate_limited` | 记录健康状态冷却，跳过 provider。 |
| `download_failed` | 先尝试同 provider 下一个候选，耗尽后 provider fallback。 |
| `low_match_score` | 先尝试同 provider 下一个候选，若整体低分则 fallback。 |
| `unsafe_content` | 跳过候选，必要时终止该 visual_type 的开放来源。 |
| `license_blocked` | 跳过候选，保留 license 拒绝原因。 |
| `provider_error` | 根据连续失败次数决定是否熔断。 |

新增事件建议：

| 事件 | 说明 |
| --- | --- |
| `asset.policy.loaded` | 当前任务加载到的 provider/fallback 策略摘要。 |
| `asset.provider.unavailable` | provider 因配置、权益、额度或健康状态不可用。 |
| `asset.provider.cooldown` | provider 进入冷却。 |
| `asset.candidate.rejected` | 候选因低匹配、安全、版权、下载失败被拒绝。 |
| `asset.quality.checked` | 最终素材通过或未通过图文质量门。 |

## 7. 新增 Provider 设计

### 7.1 UnsplashImageSearchService

职责：

- 使用 `GET /search/photos` 按 query、orientation、content_filter 搜索图片。
- 使用 `urls.raw` 派生目标尺寸图片 URL，保留 `ixid`。
- 选中并下载时触发 `links.download_location`。
- 返回候选时保存 photographer、photographer_url、unsplash_photo_id、blur_hash、color、width、height、source_url。

配置项：

| 环境变量 | 说明 |
| --- | --- |
| `UNSPLASH_ACCESS_KEY` | Unsplash API access key。 |
| `UNSPLASH_API_BASE_URL` | 默认 `https://api.unsplash.com`。 |
| `UNSPLASH_CONTENT_FILTER` | 默认 `high`。 |
| `UNSPLASH_DOWNLOAD_TRACKING_ENABLED` | 默认 `true`。 |

metadata 要求：

- `provider.unsplash.photo_id`
- `provider.unsplash.download_location`
- `provider.unsplash.download_tracked`
- `provider.unsplash.ixid_preserved`
- `provider.license.policy = "unsplash_api_terms"`
- `provider.attribution.required = true`

### 7.2 PixabayImageSearchService

职责：

- 使用 Pixabay 图片搜索 API，支持 `image_type`、`orientation`、`category`、`colors`、`safesearch`。
- 可按 `visual_type` 自动选择 `photo`、`illustration` 或 `vector`。
- 下载最终选中图片，统一入 COS 或本地 storage。

配置项：

| 环境变量 | 说明 |
| --- | --- |
| `PIXABAY_API_KEY` | Pixabay API key。 |
| `PIXABAY_API_BASE_URL` | 默认 `https://pixabay.com/api/`。 |
| `PIXABAY_SAFESEARCH` | 默认 `true`。 |

metadata 要求：

- `provider.pixabay.image_id`
- `provider.pixabay.page_url`
- `provider.pixabay.tags`
- `provider.pixabay.user`
- `provider.license.policy = "pixabay_content_license"`

### 7.3 OpenverseImageSearchService

职责：

- 使用 Openverse `/v1/images/` 搜索开放授权图片。
- 支持按 `license`、`license_type`、`source`、`extension`、`aspect_ratio`、`mature=false` 过滤。
- 对 license 风险做显式评分。

配置项：

| 环境变量 | 说明 |
| --- | --- |
| `OPENVERSE_API_BASE_URL` | 默认 `https://api.openverse.org`。 |
| `OPENVERSE_CLIENT_ID` | 可选，用于认证和更稳定额度。 |
| `OPENVERSE_CLIENT_SECRET` | 可选，用于认证。 |
| `OPENVERSE_ALLOWED_LICENSES` | 默认 `cc0,by,by-sa,pdm`。 |

metadata 要求：

- `provider.openverse.source`
- `provider.openverse.license`
- `provider.openverse.license_url`
- `provider.openverse.creator`
- `provider.openverse.foreign_landing_url`
- `provider.openverse.license_verification_status`

### 7.4 OpenAIImageGenerationService

职责：

- 使用 OpenAI Images API 生成原创图片。
- 支持模型、尺寸、质量、格式、压缩、moderation 参数配置。
- 从 `VisualSlotPlan.generation_prompt`、文章标题、段落 excerpt、style preset 和负向约束组合最终 prompt。

配置项：

| 环境变量 | 说明 |
| --- | --- |
| `OPENAI_API_KEY` | OpenAI API key。 |
| `OPENAI_IMAGE_MODEL` | 默认按当前 OpenAI Images 文档配置，例如 GPT Image 系列模型。 |
| `OPENAI_IMAGE_QUALITY` | 默认 `medium`，Premium 可用 `high`。 |
| `OPENAI_IMAGE_OUTPUT_FORMAT` | 默认 `png`，可选 `png`、`jpeg`、`webp`。 |
| `OPENAI_IMAGE_MODERATION` | 默认 strict 策略。 |

metadata 要求：

- `provider.openai.model`
- `provider.openai.prompt`
- `provider.openai.negative_prompt`
- `provider.openai.quality`
- `provider.openai.size`
- `provider.openai.output_format`
- `provider.openai.moderation`
- `provider.openai.generated_at`

### 7.5 LocalMemeTemplateService

职责：

- 提供自建精选表情包模板库，作为表情包主 fallback。
- 模板由平台人工维护，保存适用语义、情绪标签、语言、风险等级、可商用状态。
- 可将 AI 生成的短文案渲染到模板上，输出静态 PNG/WebP。

建议数据结构：

```python
class MemeTemplate(BaseModel):
    template_id: str
    title: str
    locale: str
    emotion_tags: list[str]
    intent_tags: list[str]
    risk_level: Literal["low", "medium", "high"]
    license_policy: str
    source_url: str | None
    base_image_path: str
    text_regions: list[dict]
    approved: bool
```

### 7.6 ImgflipMemeService

职责：

- 使用 `/get_memes` 获取热门模板。
- 在可配置账号下使用 `/caption_image` 生成加字 meme。
- 对 Premium `/search_memes` 作为后续增强，不作为首批必需能力。

约束：

- UGC 内容必须按语言、敏感词、模板热度、风险标签过滤。
- 默认不使用无水印能力，除非付费条款明确允许。
- 生成后的图片仍需要通过 MIME、大小、安全和质量门。

### 7.7 GiphyMemeService

职责：

- 用于 GIF/sticker 搜索和轻松社交化表达。
- 支持 rating、country、region 和 bundle 等参数。
- 文章正文默认生成静态首帧或 WebP 派生图，动图仅作为素材面板可选替换。

约束：

- 缓存必须遵守 GIPHY revalidate 要求。
- 必须保存 GIPHY ID、rating、url、source、import_datetime。
- 严肃、高风险文章默认禁用。

## 8. Mermaid 多格式输出设计

### 8.1 输出格式策略

| 场景 | 推荐格式 | 原因 |
| --- | --- | --- |
| Web 编辑器和站内预览 | SVG | 清晰、体积小、可缩放、适合内联。 |
| 公众号、邮件、第三方平台 | PNG | 兼容性更好，避免 SVG 被过滤。 |
| 导出素材包 | SVG + PNG | 同时保留可编辑和高兼容版本。 |
| PDF 报告或打印 | PDF | 适合矢量打印和正式导出。 |

### 8.2 数据结构扩展

```python
class DiagramRenderOptions(BaseModel):
    output_format: Literal["svg", "png", "pdf"] = "svg"
    theme: Literal["default", "neutral", "dark", "forest"] = "neutral"
    background: str = "transparent"
    width: int | None = None
    height: int | None = None
    scale: float = 1.0
    render_for: Literal["editor", "publish", "export"] = "editor"
```

`VisualSlotPlan.provider_constraints` 示例：

```json
{
  "diagram_kind": "flowchart",
  "render_options": {
    "output_format": "png",
    "theme": "neutral",
    "background": "transparent",
    "render_for": "publish"
  }
}
```

### 8.3 渲染与缓存

Mermaid provider 生成 cache key：

```text
sha256(mermaid_source + output_format + theme + background + width + height + scale)
```

缓存策略：

- 同一任务内相同源码和格式只渲染一次。
- SVG 继续执行 `sanitize_svg`。
- PNG/PDF 走 MIME、大小、超时和文件扩展校验。
- 存储 metadata 中保存 `mermaid_source_hash`，避免直接在公开接口暴露完整源码时过长。

### 8.4 降级规则

| 失败点 | 降级 |
| --- | --- |
| PNG 渲染失败 | 尝试 SVG。 |
| PDF 渲染失败 | 尝试 SVG + 导出时提示 PDF 不可用。 |
| Mermaid 源码校验失败 | 尝试 `svg` 概念图。 |
| Mermaid CLI 不可用 | 尝试 `svg` 或 `openai_image`。 |

## 9. 表情包搜索优化设计

### 9.1 目标链路

表情包不应再由单个 `bing_meme` 承担。建议新增 `MemeSearchOrchestrator`，内部聚合多个 meme provider：

```text
local_meme_template -> imgflip -> giphy -> bing_meme -> openai_image
```

### 9.2 表情包候选统一模型

```python
class MemeCandidateMetadata(BaseModel):
    meme_provider: str
    template_id: str | None = None
    emotion_tags: list[str]
    language: str
    is_animated: bool
    rating: str | None = None
    source_page_url: str | None = None
    license_policy: str
    ugc_risk_level: Literal["low", "medium", "high"]
    text_overlay_supported: bool
    static_derivative_required: bool = False
```

### 9.3 安全过滤

表情包候选必须经过以下过滤：

- `risk_level=high` 的文章不允许自动插入 meme。
- `intent_tags` 不包含 `humor`、`relatable`、`reaction` 时不启用表情包。
- 默认过滤政治、色情、辱骂、歧视、暴力、未成年人、医疗恐慌和金融误导内容。
- 动图必须生成静态首帧或 WebP 派生图后再进入正文。
- UGC 来源必须记录 `ugc_risk_level` 和 `filter_reason`。

### 9.4 前端展示

素材面板中表情包需要展示：

- 来源 provider。
- 是否模板生成。
- 是否 UGC。
- 是否动图转静态。
- rating 或 content filter。
- 为什么当前段落适合使用表情包。

## 10. 图文生成进一步优化

### 10.1 配图计划前置约束增强

正文生成完成后，配图规划 Agent 应输出更细的结构化字段：

- `must_include`：图片必须包含的实体、场景、对象或抽象概念。
- `must_avoid`：不能出现的对象、错误风格、敏感元素。
- `style_preset`：真实摄影、扁平插画、等距插画、信息图、社交 meme、极简图标等。
- `license_policy`：商业可用、署名可用、公有领域、仅站内预览等。
- `publish_context`：站内预览、公众号发布、博客发布、PPT/报告导出。
- `format_preference`：`svg`、`png`、`webp`、`jpg`。

### 10.2 图文一致性质量门

新增 `VisualQualityGate`：

```python
class VisualQualityResult(BaseModel):
    passed: bool
    score: int
    reasons: list[str]
    required_entities_present: bool
    forbidden_entities_absent: bool
    license_acceptable: bool
    safety_acceptable: bool
    duplicate_risk: Literal["low", "medium", "high"]
    action: Literal["accept", "try_next_candidate", "fallback_provider", "skip_slot"]
```

首批可以先用规则评分加文本 metadata 复核。后续可接入多模态模型，对最终图片本身做视觉理解复核。

### 10.3 图片去重与风格一致性

建议新增文章级 `AssetDiversityTracker`：

- 同一 provider 不应连续生成过多相似图。
- 同一摄影师、同一 source URL、同一模板不重复使用。
- 对候选图片计算 `checksum_sha256` 和 perceptual hash。
- 对 AI 生图保存 prompt hash，避免同一段重复生成。
- 对整篇文章控制风格统一度，例如全篇写实照片、全篇极简图标、或每章不同类型但不混乱。

### 10.4 派生格式与压缩

最终素材入库时建议生成派生版本：

| 派生版本 | 用途 |
| --- | --- |
| `original` | 原始最终素材或生成结果。 |
| `preview` | 编辑器正文内联预览。 |
| `thumb` | 素材面板缩略图。 |
| `publish` | 目标平台发布格式。 |

初期可先只做 `original` 和 `thumb`，后续再加异步派生任务。

### 10.5 版权和归因治理

所有外部图库和表情包 provider 必须保存统一 attribution：

```python
class AssetAttribution(BaseModel):
    provider: str
    source_url: str | None
    author_name: str | None
    author_url: str | None
    license_title: str | None
    license_url: str | None
    attribution_required: bool
    attribution_text: str | None
    verification_status: Literal["trusted_provider", "verified", "needs_review", "blocked"]
```

前端后续可以在导出 Markdown/HTML 时自动生成“图片来源与署名”区块。

## 11. 数据结构与接口影响

### 11.1 `VisualSlotPlan` 扩展建议

```python
class VisualSlotPlan(BaseModel):
    # 已有字段保持兼容
    provider_preference: list[str]
    visual_type: str
    style_preset: str | None = None
    provider_constraints: dict = Field(default_factory=dict)

    # 新增建议字段
    format_preference: list[str] = Field(default_factory=list)
    license_policy: str | None = None
    publish_context: str | None = None
    must_include: list[str] = Field(default_factory=list)
    must_avoid: list[str] = Field(default_factory=list)
```

### 11.2 `AssetCandidate` 扩展建议

```python
class AssetCandidate(BaseModel):
    # 已有字段保持兼容
    provider: str
    preview_url: str | None
    source_url: str | None
    raw_metadata: dict

    # 新增建议字段
    license_policy: str | None = None
    attribution_required: bool = False
    attribution_text: str | None = None
    safety_labels: list[str] = Field(default_factory=list)
    provider_health_snapshot: dict = Field(default_factory=dict)
```

### 11.3 `assets.metadata_json` 新增分层

建议在当前分层基础上新增：

```json
{
  "policy": {
    "provider_policy_version": "v1",
    "fallback_policy_version": "v1",
    "selected_chain": ["pexels", "unsplash", "pixabay", "svg"],
    "failure_aware_actions": []
  },
  "attribution": {
    "provider": "unsplash",
    "source_url": "...",
    "author_name": "...",
    "author_url": "...",
    "license_title": "Unsplash API Terms",
    "attribution_required": true,
    "verification_status": "trusted_provider"
  },
  "derivatives": {
    "original": {"url": "...", "content_type": "image/jpeg"},
    "thumb": {"url": "...", "content_type": "image/webp"}
  },
  "quality_gate": {
    "passed": true,
    "score": 86,
    "reasons": ["段落核心实体匹配", "图片方向适合正文内联"]
  }
}
```

### 11.4 API 文档影响

本设计进入实现后，需要同步更新 `docs/api/ai-core-creation-api.md`：

- `visual_preference` 增加 `unsplash`、`pixabay`、`openverse`、`openai_image`、`local_meme_template`、`imgflip`、`giphy`。
- `GET /api/articles/{article_id}/assets` 响应增加 `attribution`、`derivatives`、`policy`、`quality_gate` 相关字段说明。
- SSE 事件表增加 `asset.policy.loaded`、`asset.provider.unavailable`、`asset.provider.cooldown`、`asset.candidate.rejected`、`asset.quality.checked`。
- 环境变量表增加新增 provider 的 API key、base URL、超时、格式和安全配置。

## 12. 配置项建议

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `IMAGE_PROVIDER_POLICY_CONFIG` | `null` | JSON/YAML 字符串或配置文件路径，定义 provider policy。 |
| `IMAGE_FALLBACK_POLICY_CONFIG` | `null` | JSON/YAML 字符串或配置文件路径，定义 visual_type fallback policy。 |
| `UNSPLASH_ACCESS_KEY` | `null` | Unsplash API access key。 |
| `UNSPLASH_API_BASE_URL` | `https://api.unsplash.com` | Unsplash API base URL。 |
| `PIXABAY_API_KEY` | `null` | Pixabay API key。 |
| `PIXABAY_API_BASE_URL` | `https://pixabay.com/api/` | Pixabay API base URL。 |
| `OPENVERSE_API_BASE_URL` | `https://api.openverse.org` | Openverse API base URL。 |
| `OPENVERSE_CLIENT_ID` | `null` | Openverse 可选认证 client id。 |
| `OPENVERSE_CLIENT_SECRET` | `null` | Openverse 可选认证 client secret。 |
| `OPENAI_IMAGE_MODEL` | `null` | OpenAI Images provider 使用的模型名。 |
| `OPENAI_IMAGE_QUALITY` | `medium` | OpenAI 图片质量配置。 |
| `OPENAI_IMAGE_OUTPUT_FORMAT` | `png` | OpenAI 图片输出格式。 |
| `MERMAID_DEFAULT_OUTPUT_FORMAT` | `svg` | Mermaid 默认输出格式。 |
| `MERMAID_PUBLISH_OUTPUT_FORMAT` | `png` | 发布场景默认图表格式。 |
| `GIPHY_API_KEY` | `null` | GIPHY API key。 |
| `IMGFLIP_USERNAME` | `null` | Imgflip 生成接口账号。 |
| `IMGFLIP_PASSWORD` | `null` | Imgflip 生成接口密码。 |
| `LOCAL_MEME_TEMPLATE_DIR` | `backend/assets/meme-templates` | 本地精选表情包模板目录。 |
| `ASSET_QUALITY_GATE_ENABLED` | `true` | 是否启用最终图文质量门。 |
| `ASSET_DERIVATIVES_ENABLED` | `false` | 是否启用素材派生格式生成。 |

## 13. 分阶段实施计划

### 13.1 第一阶段：策略配置化

目标：

- 新增 `ProviderPolicy`、`FallbackPolicy` 和 `ImageProviderPolicyEngine`。
- 将 `_VISUAL_TYPE_DEFAULTS`、`_COST_TIERS` 和 provider 可用性检查迁移到配置化策略。
- 保持现有六个 provider 行为兼容。
- 补充 provider 不可用、policy loaded、cooldown 等事件。

验证：

- 单元测试覆盖不同 visual_type、权益、额度、配置缺失和高风险场景。
- 回归现有 `test_multi_source_image_services.py`。

### 13.2 第二阶段：新增图库来源

目标：

- 接入 `unsplash`、`pixabay`、`openverse`。
- 统一候选 metadata、license、attribution 和下载入库逻辑。
- 增强 `AssetSelector` 对 license 和 attribution 的评分权重。

验证：

- mock provider 测试覆盖候选解析、下载、MIME 校验、license metadata。
- 真实 key 可选 smoke，确保至少一个真实图库 provider 能完成搜索、下载、入库和编辑器预览。

### 13.3 第三阶段：OpenAI Images provider

目标：

- 新增 `OpenAIImageGenerationService`。
- 接入现有 `ai_image_generation` 权益和额度。
- 保存模型、prompt、格式、质量、安全和成本 metadata。

验证：

- mock 模式生成本地 SVG 或测试 PNG。
- 真实模式可选 smoke，验证生成 payload、存储和前端展示。

### 13.4 第四阶段：Mermaid 多格式

目标：

- `MermaidDiagramService` 支持 `svg`、`png`、`pdf`。
- 支持 `DiagramRenderOptions`、render cache 和格式 fallback。
- 存储派生格式 metadata。

验证：

- 本地 Mermaid CLI 可用时测试 SVG 和 PNG。
- Mermaid CLI 不可用时测试策略层 fallback。

### 13.5 第五阶段：表情包多源

目标：

- 新增 `local_meme_template`、`imgflip`、`giphy` provider。
- 建立 `MemeSearchOrchestrator` 或在 registry 中以普通 provider 接入。
- 增加表情包安全过滤和动图静态派生策略。

验证：

- 本地模板库 deterministic 测试。
- Imgflip/GIPHY mock 响应测试。
- 高风险文章禁用表情包测试。

### 13.6 第六阶段：图文质量闭环

目标：

- 新增 `VisualQualityGate`。
- 新增素材派生图和去重策略。
- 导出时支持图片来源与署名信息。

验证：

- 单元测试覆盖 `accept`、`try_next_candidate`、`fallback_provider`、`skip_slot`。
- 浏览器验证素材面板展示质量门和 attribution 信息。

## 14. 测试与验收标准

### 14.1 自动化测试

后端测试：

- provider policy 加载和默认配置回退。
- 每种 visual_type 的 fallback chain。
- 配置缺失、权益缺失、额度耗尽和 provider 熔断。
- Unsplash / Pixabay / Openverse 候选解析和 metadata。
- Mermaid SVG/PNG/PDF 输出路径和失败降级。
- Meme 多源轮询和高风险禁用。
- `assets.metadata_json` 新字段兼容旧字段。

前端测试：

- 新 provider 中文名称、素材类型和来源展示。
- attribution、license、quality gate、derivatives 展示。
- 表情包动图转静态标记展示。
- Mermaid 不同格式素材预览。

### 14.2 浏览器验收

至少覆盖以下场景：

- 真实照片文章命中 `pexels` 或 `unsplash`，下载入库并显示 attribution。
- 公共知识文章命中 `openverse`，显示 license 和待核验状态。
- 原创概念文章在图库失败后 fallback 到 `openai_image` 或 `svg`。
- 技术教程文章生成 Mermaid PNG，并能在编辑器中预览。
- 轻松幽默段落优先命中本地 meme 模板，非幽默段落不插表情包。
- 高风险文章禁用开放 meme 和泛搜索源。

### 14.3 完成定义

本优化进入 `Ready for Human QA` 需要满足：

- 代码实现完成且与现有六 provider 兼容。
- 自动化测试通过。
- 被触发的 API 文档、状态文档和环境变量文档已更新。
- 浏览器验收截图保存到 `output/`。
- 最终回复明确说明验证方式和结果。
- 未经用户明确要求，不执行 `git commit`、`git push`、PR 或部署。

## 15. 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 第三方 API 频率限制 | 配图失败或延迟升高 | provider health、cooldown、fallback、mock mode。 |
| 版权和归因不完整 | 发布风险 | attribution metadata、license policy、导出署名区块。 |
| AI 生图成本过高 | 用户额度消耗和账单风险 | 成本 tier、额度检查、只在必要时 fallback。 |
| 表情包 UGC 风险 | 不适合严肃文章或品牌内容 | 本地模板优先、高风险禁用、rating/filter。 |
| Mermaid CLI 运行时不稳定 | 图表生成失败 | CLI 可用性检查、超时、SVG fallback。 |
| 图片格式不兼容发布平台 | 发布后图片不显示 | 按 publish_context 选择 PNG/WebP 派生图。 |
| 质量门误杀好图 | 文章少图 | 阈值按 provider 分层，记录 reject reason，可人工替换。 |

## 16. 后续迭代记录

| 日期 | 版本 | 记录 |
| --- | --- | --- |
| 2026-05-21 | v0.1 | 创建设计方案。 |
