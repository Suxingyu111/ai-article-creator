# 文章多来源智能配图服务架构设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：文章配图策略选择、多来源图片 Provider、AI 生图、流程图渲染、图标检索、表情包检索、SVG 概念图、腾讯云 COS 统一存储、素材安全与可观测性
- 创建日期：2026-05-21
- 负责人：Codex

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-21 | Review | 根据多来源智能配图扩展方案创建正式设计文档，覆盖 `ImageSearchService` 抽象接口、`ImageServiceStrategy` 策略选择器、Nano Banana、Mermaid、Iconify、Bing 表情包、SVG 概念图和 COS 统一上传。 |
| v0.2 | 2026-05-21 | Approved | 用户明确要求根据当前设计文档进行完整开发实现，设计进入执行状态。 |
| v0.3 | 2026-05-21 | Approved | 完成首轮实现复核，补充额度/CLI 降级、Iconify 语义卡片、外部下载 MIME 校验、COS fake client 测试、分层 metadata 和前端素材证据展示。 |

## 1. 背景与问题

### 1.1 背景

当前 AI 图文创作核心链路已经支持文章任务创建、标题生成、大纲生成、正文生成、正文语义解析、配图槽位规划、Pexels 候选池搜索、素材语义评分、SVG fallback、素材落库和正文内联插入。系统已经从“文章尾部追加配图建议”升级为“基于正文段落锚点插入配图”。

但是当前可用的真实外部配图来源仍主要依赖 Pexels 图库。Pexels 适合真实场景、城市、人物、办公、自然和生活方式类图片，但无法覆盖所有图文创作场景。技术类文章、教程类文章、观点类文章、轻松幽默类文章、抽象概念类文章需要更丰富的视觉表达方式。

本期目标是在现有正文语义驱动配图系统之上，新增多来源配图能力，让 AI 根据文章内容和段落语义智能选择最合适的配图来源，并且把所有最终素材统一上传到腾讯云 COS，形成可长期扩展的素材服务架构。

### 1.2 当前配图方式的局限

| 场景 | 当前问题 | 需要的能力 |
| --- | --- | --- |
| 技术类文章 | 图库无法生成流程图、架构图、时序图。 | Mermaid 图表生成。 |
| 列表说明 | 图库图片过重，无法轻量表达每个要点。 | Iconify 开源图标和图标卡片。 |
| 轻松幽默 | Pexels 风格正式，缺少传播感和情绪张力。 | 表情包搜索或轻量幽默插画。 |
| 抽象概念 | 图库难以表达关系、模型、方法论。 | SVG 概念示意图或 AI 生图。 |
| 创意封面 | 通用图库缺乏独特性，容易撞图。 | Nano Banana / Gemini AI 生图。 |
| 生产部署 | 本地 `/generated-assets` 无法支撑多实例和长期访问。 | 腾讯云 COS 统一存储。 |

### 1.3 根因总结

当前问题不是 Pexels 本身质量不足，而是系统缺少“Provider 策略层”和“统一素材持久化层”。如果继续在现有 `AssetGenerator` 中堆 provider 分支，后续每新增一种配图来源都会修改核心工作流，导致代码耦合、降级逻辑混乱、测试困难、成本和权限控制分散。

因此需要把配图系统拆成三层：

- 智能规划层：AI 根据正文段落生成 `VisualSlotPlan`，描述需要什么视觉，而不是直接决定所有工程细节。
- 策略选择层：`ImageServiceStrategy` 根据视觉意图、用户权益、额度、配置、provider 健康度和风险等级选择 provider fallback chain。
- Provider 执行层：每种配图方式实现统一的 `ImageSearchService` 接口，候选采集、生成和持久化流程可互换。

## 2. 设计目标

### 2.1 产品目标

- 让 AI 能根据正文内容自动选择 Pexels、Nano Banana、Mermaid、Iconify、表情包或 SVG 概念图。
- 技术、教程、商业、科普、娱乐、观点等不同文章类型都能获得贴合内容的配图。
- 图片不再只是“有图”，而是能解释流程、强化观点、调节情绪或提升传播效果。
- 最终文章中的每张图片都能说明“为什么选它、它对应哪一段、来自哪里、是否经过 fallback”。
- 用户无需手动选择复杂 provider；系统默认自动判断，只保留必要的偏好和高级设置。

### 2.2 架构目标

- 新增配图方式时，只添加一个 Service 实现类并注册到策略器，不修改核心 runner 的主流程。
- 所有 provider 统一返回候选、评分证据、最终素材 payload 和 metadata。
- 所有最终素材统一经由 `AssetStorageService` 上传到 COS；本地存储只作为测试或开发 fallback。
- 候选采集、候选评分、最终持久化分离；只上传最终选中素材，不上传所有候选。
- Provider 失败、低匹配、权限不足或额度不足时，可以稳定 fallback，不阻断文章完成。
- 重要行为通过 SSE 事件和 `assets.metadata_json` 可观测、可回放、可排查。

### 2.3 工程目标

- 保留现有 `VisualSlotPlan`、`AssetCandidate`、`AssetMatchAssessment`、`AssetPlacementResult` 等结构化模型。
- 把现有 Pexels 候选池和 SVG fallback 迁移到新接口之下，先保持行为兼容。
- 统一配置项、错误码、日志字段、测试 fixture 和 provider mock。
- 让 provider 级单元测试可以独立运行，不依赖完整文章生成流程。
- 为后续图片压缩、CDN 缓存、临时文件清理、素材替换和手动重新生成预留接口。

### 2.4 非目标

首批不实现以下能力：

- 用户在编辑器内进行图片局部重绘、擦除、扩图和多轮修图。
- 自建图片版权审核平台或商用授权交易系统。
- 自训练图片相似度模型、向量召回和企业素材库。
- 多平台发布后的细粒度图片排版适配。
- 把所有候选素材长期保存为平台图库。
- 自动绕过第三方图库、搜索引擎或表情包站点的访问限制。

## 3. 当前项目事实

### 3.1 已有后端基础

当前代码已经具备以下事实基础：

- `ArticleCreationRunner` 已串联正文生成、语义 block 解析、配图计划、素材生成、素材落库和文章版本创建。
- `VisualSlotPlan` 已能表达 `visual_type`、`provider_preference`、段落锚点、插入规则、搜索词、生成 prompt、正负向约束和匹配阈值。
- `AssetGenerator` 已支持 Pexels 候选池、候选下载、SVG fallback、本地文件保存和基础 metadata。
- `AssetSelector` 已支持候选语义评分、质量评分、位置适配评分、来源可靠性评分和重复惩罚。
- `ArticleComposer` 已支持按 `target_block_id` 和段落位置把素材插入正文。
- `assets` 表已保存 provider、asset_type、source_url、author、storage_url 和 metadata_json。
- SSE 事件已覆盖 `asset.plan.created`、`asset.slot.started`、`asset.candidates.created`、`asset.candidates.scored`、`asset.completed`、`asset.placement.completed` 和 `asset.all_completed`。

### 3.2 当前不足

- Provider 选择逻辑仍分散在 `AssetGenerator` 和 runner 中，没有独立策略器。
- `AssetGenerator.collect_candidates()` 当前主要只识别 Pexels 和 SVG fallback。
- 真实素材仍保存到本地 `GENERATED_ASSETS_DIR`，不适合多实例部署。
- Gemini、Mermaid、Iconify、Bing 表情包、COS 上传尚未形成可运行服务。
- `VisualStrategy` 仍包含旧的 `giphy`，本期需要新增或替换为更明确的 `bing_meme` / `meme` 表达。
- 前端素材面板目前可以展示 provider 和匹配证据，但还没有区分流程图、图标卡片、表情包、AI 生图等不同素材类型。

## 4. 外部依据与技术假设

### 4.1 Gemini / Nano Banana 图片生成

Google Gen AI Python SDK 支持通过 Gemini 图片模型生成图片。设计上使用可配置模型名，例如 `GEMINI_IMAGE_MODEL=gemini-2.5-flash-image` 或后续可用的图片模型。调用时通过 `response_modalities=["IMAGE"]` 请求图片输出，并通过返回 part 中的 `inline_data` / 图片对象获取最终图片。

设计约束：

- 生图 provider 必须配置 `GEMINI_API_KEY` 和 `GEMINI_IMAGE_MODEL` 才可用。
- 生图前必须检查会员权益和 `ai_image_generation` 额度。
- prompt 必须来自段落语义、文章标题、视觉意图和风格约束，不允许只使用标题。
- 生图失败不阻断文章完成，应 fallback 到 Pexels 或 SVG。
- 生图结果仍需经过语义评分和安全 metadata 记录，不能因为是 AI 生图就自动通过。

### 4.2 Mermaid CLI

Mermaid CLI 支持使用 `mmdc` 把 Mermaid 源码渲染为 SVG、PNG 或 PDF，并支持主题、宽高、背景色、配置文件和 Puppeteer 配置。本项目首选后端渲染为 SVG，再上传 COS。

设计约束：

- Mermaid 源码由 AI 生成，但必须经过后端白名单校验。
- CLI 调用必须使用参数数组，不拼接 shell 字符串。
- 渲染过程必须设置超时、临时目录、最大源码长度、最大节点数和最大边数。
- 渲染失败时保留错误原因，fallback 到 SVG 概念图。

### 4.3 Iconify API

Iconify API 支持 `/search` 搜索图标，返回图标 ID、图标集信息和授权信息；也支持 `/{prefix}/{name}.svg` 直接返回 SVG 图标。本项目不把裸图标直接插入文章，而是生成统一视觉比例的图标卡片或图标组。

设计约束：

- Iconify 图标适合低成本视觉增强，不应消耗 AI 生图额度。
- 必须保存 icon 名称、prefix、collection、license、source_url 或 API 来源。
- 图标 SVG 仍要经过 SVG 安全清洗或使用受控模板嵌入。

### 4.4 Bing 图片搜索表情包

表情包搜索建议基于正式的 Bing Image Search API，而不是直接抓取 Bing 页面。表情包素材版权和内容风险高于 Pexels、Iconify 和 Mermaid，因此默认只在轻松幽默文章或段落情绪明确需要时启用。

设计约束：

- 查询必须启用 `safeSearch`，默认 `Strict`，最低不能低于 `Moderate`。
- 必须保存来源页面 URL、缩略图 URL、host、license 或相关 metadata。
- 不应把所有搜索结果上传 COS，只上传最终选中图片。
- 商业、严肃、医疗、金融、法律等场景默认禁用自动表情包插入。

### 4.5 腾讯云 COS

腾讯云 COS Python SDK 支持通过 `CosConfig` 和 `CosS3Client` 上传对象，可使用 `upload_file` 或 `put_object`。本项目把 COS 作为生产环境统一素材存储层。

设计约束：

- 所有最终素材统一上传 COS，包括 Pexels 下载图、Gemini 生图、Mermaid SVG、Iconify 图标卡片、表情包和 SVG 概念图。
- 对象 key 必须按用户、文章、任务、slot 分层，便于清理和审计。
- 生产环境 `storage_url` 应返回 COS 或 CDN 可访问 URL，而不是本地路径。
- 首批不上传未选中候选，避免存储浪费和版权风险。

## 5. 总体架构

### 5.1 架构分层

```mermaid
flowchart TB
    Runner["ArticleCreationRunner\n文章创作工作流"] --> Orchestrator["VisualAssetOrchestrator\n配图编排服务"]
    Orchestrator --> Strategy["ImageServiceStrategy\n策略选择器"]
    Strategy --> Registry["ImageServiceRegistry\nProvider 注册表"]
    Registry --> Pexels["PexelsImageSearchService"]
    Registry --> Gemini["NanoBananaImageService"]
    Registry --> Mermaid["MermaidDiagramService"]
    Registry --> Iconify["IconifyIconService"]
    Registry --> Meme["BingMemeImageService"]
    Registry --> Svg["SvgConceptDiagramService"]
    Orchestrator --> Selector["AssetSelector\n候选评分与选择"]
    Orchestrator --> Storage["AssetStorageService\n统一存储"]
    Storage --> COS["Tencent COS"]
    Storage --> Local["Local Storage\n测试/开发 fallback"]
    Orchestrator --> Assets["assets 表\n素材记录"]
    Orchestrator --> Events["article_run_events\nSSE 事件"]
```

### 5.2 核心原则

- runner 只关心“配图阶段完成了哪些素材和放在哪里”，不关心每个 provider 的调用细节。
- strategy 只负责选择 provider 和 fallback chain，不负责下载、渲染或上传。
- service 只负责某一种 provider 的候选采集和最终素材生成，不直接写数据库。
- storage 只负责把最终 bytes 或本地文件持久化为稳定 URL，不理解文章语义。
- selector 只负责评分和选择，不直接触发 provider fallback。
- orchestrator 负责串联 slot、strategy、service、selector、storage、events 和 `Asset` 落库。

## 6. 核心模块设计

### 6.1 `ImageSearchService` 抽象接口

建议新增文件：

- `backend/app/services/images/base.py`
- `backend/app/services/images/registry.py`
- `backend/app/services/images/strategy.py`
- `backend/app/services/images/orchestrator.py`

接口草案：

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.ai.schemas import AssetCandidate, SelectedAssetCandidate, VisualSlotPlan


@dataclass(frozen=True)
class ImageServiceContext:
    run_id: str
    article_id: str
    user_id: str
    target_platform: str
    user_plan: str
    entitlements: set[str]
    quota_snapshot: dict[str, int]
    request_id: str | None = None


@dataclass(frozen=True)
class ServiceAvailability:
    available: bool
    reason: str | None = None
    required_entitlement: str | None = None
    required_config: str | None = None


@dataclass(frozen=True)
class GeneratedAssetPayload:
    provider: str
    asset_type: str
    content: bytes
    content_type: str
    extension: str
    source_url: str | None
    author_name: str | None
    author_url: str | None
    metadata: dict


class ImageSearchService(Protocol):
    provider: str

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        ...

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        ...

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        ...
```

说明：

- `collect_candidates()` 可以返回真实候选，也可以返回“可生成候选”。例如 Mermaid、SVG、Nano Banana 可以先返回一个待生成候选，再在 `generate_payload()` 中真正渲染或生成。
- `GeneratedAssetPayload` 不包含 `storage_url`，因为上传由 `AssetStorageService` 统一完成。
- service 不写数据库、不扣额度、不发最终事件；这些由 orchestrator 或 quota service 统一控制。

### 6.2 `ImageServiceRegistry`

职责：

- 注册所有 provider service。
- 根据 provider 名称取 service。
- 暴露 provider 能力清单，供策略器和测试使用。
- 避免在 runner 中硬编码 provider 分支。

接口草案：

```python
class ImageServiceRegistry:
    def __init__(self, services: list[ImageSearchService]) -> None:
        self._services = {service.provider: service for service in services}

    def get(self, provider: str) -> ImageSearchService:
        if provider not in self._services:
            raise UnknownImageProviderError(provider)
        return self._services[provider]

    def has(self, provider: str) -> bool:
        return provider in self._services

    def providers(self) -> list[str]:
        return list(self._services)
```

### 6.3 `ImageServiceStrategy`

职责：

- 根据 `VisualSlotPlan` 和上下文选择 provider fallback chain。
- 尊重用户显式 `visual_preference`，但不让用户偏好压过安全、权限和工程可用性。
- 针对不同视觉意图选择最匹配 provider。
- 过滤当前不可用 provider，并记录原因。

输入：

- `VisualSlotPlan.visual_type`
- `VisualSlotPlan.provider_preference`
- `VisualSlotPlan.visual_intent`
- `VisualSlotPlan.paragraph_excerpt`
- `VisualSlotPlan.generation_prompt`
- 用户权益和配额
- provider 配置可用性
- provider 健康状态和失败历史
- 目标平台和文章语气

输出：

```python
@dataclass(frozen=True)
class ProviderDecision:
    slot_id: str
    selected_provider: str
    fallback_chain: list[str]
    reason: str
    skipped_providers: list[dict]
    cost_tier: str
    risk_level: str
```

策略矩阵：

| `visual_type` / 场景 | 首选 provider | 降级链 |
| --- | --- | --- |
| `real_photo`，真实人物、城市、办公、自然 | `pexels` | `nano_banana` -> `svg` |
| `generated_image`，创意封面、原创插画 | `nano_banana` | `pexels` -> `svg` |
| `diagram`，流程、架构、时序、步骤 | `mermaid` | `svg` |
| `icon`，列表、小标题、概念符号 | `iconify` | `svg` |
| `concept_svg`，抽象概念、方法论、关系模型 | `svg` | `mermaid` -> `nano_banana` |
| `humor_meme`，吐槽、轻松幽默、社交传播 | `bing_meme` | `nano_banana` -> 跳过 |

注意：当前 `VisualSlotPlan.visual_type` 还没有 `humor_meme`。本期可以先在 `visual_type` 中新增该类型，或用 `metadata.intent_tags=["humor", "meme"]` 过渡。

### 6.4 `VisualAssetOrchestrator`

`VisualAssetOrchestrator` 是 runner 和 provider 体系之间的门面服务。

主流程：

1. 接收 `ArticleRun`、`Article` 和 `VisualAssetPlan`。
2. 为每个 slot 构造 `ImageServiceContext`。
3. 调用 `ImageServiceStrategy.decide()` 获得 fallback chain。
4. 按 fallback chain 逐个尝试 provider。
5. 调用 provider `collect_candidates()`。
6. 调用 `AssetSelector.select_best()` 评分选择候选。
7. 如果候选未通过阈值，进入下一个 provider。
8. 调用 provider `generate_payload()` 生成最终内容。
9. 调用 `AssetStorageService.store()` 上传 COS 或本地存储。
10. 写入 `Asset` 记录。
11. 生成 `AssetPlacementResult`。
12. 发布 SSE 事件。

关键要求：

- 任一 slot 失败不应导致整篇文章失败。
- 所有 provider 失败时发布 `asset.slot.skipped`，并记录完整失败链。
- 生图、表情包等高成本或高风险 provider 必须在调用前完成权益、额度和风险检查。
- Pexels、Bing 等外部图片下载失败时，应尝试下一个已评分候选，而不是立即退回 SVG。

## 7. Provider 设计

### 7.1 `PexelsImageSearchService`

适用场景：

- 真实场景。
- 城市、办公、人物、自然、生活方式。
- 段落氛围图和真实图片主视觉。

候选采集：

- 使用 `search_queries`，优先英文 query，同时保留中文 query。
- 每个 slot 最多 3-5 个 query。
- 每个 query 默认请求 `per_page=12`。
- 根据 `aspect_ratio` 设置 `orientation`。
- 保存 `photo.id`、`url`、`src`、`alt`、`photographer`、`photographer_url`、`avg_color`、`width`、`height`。

持久化：

- 只下载最终选中图片。
- 下载后检查 MIME、扩展名、大小和尺寸。
- 上传 COS 后保存 `storage_url`。

降级：

- 无 API key、无候选、低匹配、下载失败全部候选后，进入下一 provider。

### 7.2 `NanoBananaImageService`

适用场景：

- 创意封面。
- 原创插画。
- 图库无法找到的抽象视觉。
- 需要统一风格的组图。
- 轻松幽默但不适合真实表情包版权风险的场景。

输入 prompt 结构：

```json
{
  "article_title": "文章标题",
  "paragraph_excerpt": "目标段落摘要",
  "visual_intent": "图片要表达的核心意思",
  "style": "现代插画 / 轻松幽默 / 专业科技 / 极简信息图",
  "composition": "主体、背景、动作、构图",
  "aspect_ratio": "16:9",
  "must_include": ["必须出现的元素"],
  "must_avoid": ["logo", "watermark", "错误文字", "真实人物肖像"]
}
```

服务行为：

- `collect_candidates()` 返回一个或多个生成候选，不立即调用生图。
- `generate_payload()` 调用 Gemini 图片模型。
- 保存 prompt、negative prompt、模型名、aspect_ratio、响应耗时、重试次数、内容安全结果。
- 生图失败或图片为空时 fallback。

配额：

- 需要 `ai_image_generation` 权益。
- 每成功生成并通过持久化的图片扣减 1 次额度。
- 如果 provider 调用失败且无最终素材，不扣额度。
- 如果生成成功但后续被评分拒绝，是否扣费需要在实现前由产品确认；建议首批按“调用成功即消耗外部成本，记录内部成本但不扣用户额度”处理，避免用户感知不公平。

### 7.3 `MermaidDiagramService`

适用场景：

- 流程图。
- 架构图。
- 决策树。
- 时序图。
- 状态流转图。
- 步骤型教程。

AI 输出要求：

```json
{
  "diagram_type": "flowchart",
  "title": "图表标题",
  "description": "图表说明",
  "mermaid_source": "flowchart TD\nA[开始] --> B[处理]\nB --> C[完成]"
}
```

允许图类型首批建议：

- `flowchart`
- `sequenceDiagram`
- `stateDiagram-v2`
- `journey`

首批暂不开放或谨慎开放：

- `classDiagram`
- `erDiagram`
- `gitGraph`
- `mindmap`
- `pie`

安全校验：

- 最大源码长度：建议 8000 字符。
- 最大节点数：建议 30。
- 最大边数：建议 50。
- 单个节点文本最大 40 个中文字符或 80 个英文字符。
- 禁止 `click`、`href`、`javascript:`、`<script`、`<foreignObject`。
- 禁止外部图片和外部链接。

渲染：

- 使用 `mmdc` 渲染为 SVG。
- 使用临时目录写入 `.mmd` 和输出 `.svg`。
- `subprocess.run([...], timeout=settings.mermaid_render_timeout_seconds, check=True)`。
- 渲染后再次执行 SVG sanitizer。
- 上传 COS。

metadata：

- `mermaid_source`
- `diagram_type`
- `render_engine`
- `render_command_version`
- `theme`
- `node_count`
- `edge_count`
- `sanitizer_result`

### 7.4 `IconifyIconService`

适用场景：

- 列表说明。
- 小标题视觉增强。
- 概念关键词。
- 流程节点图标。
- 文章信息卡片中的符号。

候选采集：

- 调用 Iconify `/search`。
- 优先稳定图标集，例如 `lucide`、`mdi`、`material-symbols`、`tabler`。
- 保存 icon id、prefix、name、collection、license、author。
- 每个 slot 默认取 8-16 个候选。

最终生成：

- 获取最终 icon SVG。
- 用后端模板生成图标卡片 SVG，而不是直接插入裸 SVG。
- 图标卡片包含图标、标题、短说明，可按文章主题设置颜色。
- SVG 清洗后上传 COS。

metadata：

- `icon_id`
- `icon_prefix`
- `icon_name`
- `collection_name`
- `license_title`
- `license_spdx`
- `iconify_source`
- `card_template`

### 7.5 `BingMemeImageService`

适用场景：

- 轻松幽默文章。
- 吐槽类观点。
- 社交传播内容。
- 段落需要情绪转折、夸张表达或缓和严肃感。

启用条件：

- 文章 tone 明确为轻松、幽默、娱乐、吐槽或口语化。
- AI 对 slot 标记 `intent_tags` 包含 `meme` / `humor`。
- 用户权益允许 `meme_search`。
- 当前目标平台允许使用外部表情包素材。

禁用或谨慎场景：

- 医疗、金融、法律、教育严肃说明。
- 企业正式白皮书。
- 涉及真实人物、政治、灾难、未成年人、敏感群体。
- 用户未启用表情包偏好时。

候选采集：

- 使用 Bing Image Search API。
- query 由 AI 生成，但后端追加安全限定词，例如 `meme`、`reaction image`、`funny expression`。
- `safeSearch=Strict`。
- 默认只取前 10-20 个候选。
- 记录来源页、缩略图、内容 URL、host、license、尺寸。

持久化：

- 只下载最终候选。
- 检查 MIME、大小、尺寸。
- 对 GIF 是否支持首批需要产品确认；建议首批只支持静态图片，GIF 后续单独处理。
- 上传 COS。

风险处理：

- 低置信度或来源不明时跳过，不使用 SVG 强行模拟表情包。
- metadata 中必须保留来源和搜索 query。
- 前端应展示“来源：Bing 图片搜索 / 原站点”的归因信息。

### 7.6 `SvgConceptDiagramService`

适用场景：

- 抽象概念。
- 方法论框架。
- 简单关系图。
- 两三层结构。
- 无法依赖真实图库表达的轻量解释图。

设计原则：

- AI 不直接输出任意 SVG。
- AI 输出受控 JSON DSL。
- 后端使用模板渲染 SVG。
- 模板根据图形类型、段落语义、主题色和布局变化，避免所有 SVG 长得一样。

DSL 草案：

```json
{
  "diagram_kind": "three_steps",
  "title": "从输入到行动",
  "subtitle": "把松散信息转化为可执行计划",
  "nodes": [
    {"id": "input", "label": "输入", "description": "收集资料"},
    {"id": "process", "label": "整理", "description": "归纳重点"},
    {"id": "action", "label": "行动", "description": "执行下一步"}
  ],
  "edges": [
    {"from": "input", "to": "process"},
    {"from": "process", "to": "action"}
  ],
  "palette": "blue_green",
  "aspect_ratio": "16:9"
}
```

安全要求：

- 所有文本都必须 HTML escape。
- 禁止 `script`、`foreignObject`、事件属性、外部 URL。
- 限制节点数量、文本长度和颜色白名单。
- 输出后执行 sanitizer。

## 8. 统一存储设计

### 8.1 `AssetStorageService`

接口草案：

```python
@dataclass(frozen=True)
class AssetStorageInput:
    user_id: str
    article_id: str
    run_id: str
    slot_id: str
    provider: str
    asset_type: str
    content: bytes
    content_type: str
    extension: str
    metadata: dict


@dataclass(frozen=True)
class StoredAsset:
    storage_url: str
    storage_key: str
    storage_backend: str
    content_type: str
    size_bytes: int
    checksum_sha256: str
    metadata: dict


class AssetStorageService(Protocol):
    async def store(self, payload: AssetStorageInput) -> StoredAsset:
        ...
```

### 8.2 COS 对象 key 规则

建议对象 key：

```text
article-assets/users/{user_id}/articles/{article_id}/runs/{run_id}/slots/{slot_id}/{provider}-{asset_id}.{ext}
```

如果上传时还没有 `asset_id`，可以先使用：

```text
article-assets/users/{user_id}/articles/{article_id}/runs/{run_id}/slots/{slot_id}/{provider}-{timestamp}-{hash}.{ext}
```

### 8.3 存储 metadata

上传后写入 `assets.metadata_json.storage`：

```json
{
  "storage": {
    "backend": "tencent_cos",
    "bucket": "example-bucket",
    "region": "ap-guangzhou",
    "key": "article-assets/users/user_1/articles/article_1/runs/run_1/slots/asset_slot_1/pexels-asset_1.jpg",
    "url": "https://cdn.example.com/article-assets/...",
    "content_type": "image/jpeg",
    "size_bytes": 482133,
    "checksum_sha256": "..."
  }
}
```

### 8.4 缓存策略

- 生成后不会变更的素材使用长期缓存：`Cache-Control: public, max-age=31536000, immutable`。
- 如果未来支持用户替换同一个 slot，应使用新 key，不覆盖旧对象。
- 私有素材或未发布草稿是否使用公开 URL，需要结合产品发布模型再确认。首批可沿用公开可读或 CDN 公开访问。

### 8.5 本地 fallback

本地开发和测试保留 `LocalAssetStorageService`：

- backend 测试不依赖 COS 凭证。
- 兼容现有 `/generated-assets/{run_id}/{file}`。
- 当 `ASSET_STORAGE_BACKEND=local` 时启用。

生产环境应默认 `ASSET_STORAGE_BACKEND=tencent_cos`，未配置 COS 时启动阶段给出明确 warning 或禁用生产创作。

## 9. 数据模型与 Schema 调整

### 9.1 Provider 枚举

当前前后端 `VisualStrategy` 建议从：

```text
pexels | mermaid | iconify | giphy | svg | nano_banana
```

调整为：

```text
pexels | nano_banana | mermaid | iconify | bing_meme | svg
```

兼容策略：

- API 入参短期保留 `giphy`，后端归一化为 `bing_meme` 或拒绝并返回迁移提示。
- 前端文案从“GIPHY 表情包”调整为“表情包搜索”。
- 数据库中历史 `provider=giphy` 不迁移，展示时兼容。

### 9.2 `VisualSlotPlan` 增强

建议新增字段：

```python
class VisualSlotPlan(BaseModel):
    # existing fields ...
    intent_tags: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    style_preset: str | None = None
    provider_constraints: dict[str, Any] = Field(default_factory=dict)
```

用途：

- `intent_tags`：表达 `humor`、`meme`、`technical`、`architecture`、`cover`、`icon_card` 等。
- `risk_level`：让策略器在高风险段落中禁用表情包或外部图片。
- `style_preset`：给 Nano Banana、SVG 和 Iconify 卡片统一视觉风格。
- `provider_constraints`：保存 Mermaid 图类型、Iconify 图标集、Bing safeSearch 等 provider 特定约束。

### 9.3 `AssetCandidate` 增强

建议新增字段：

```python
class AssetCandidate(BaseModel):
    # existing fields ...
    content_type: str | None = None
    license_title: str | None = None
    license_url: str | None = None
    provider_score: int | None = Field(default=None, ge=0, le=100)
    risk_flags: list[str] = Field(default_factory=list)
```

### 9.4 `assets.metadata_json` 建议结构

```json
{
  "slot": {
    "slot_id": "asset_slot_1",
    "section_id": "section_1",
    "target_block_id": "section_1_p2",
    "paragraph_index": 2,
    "anchor_hash": "abc123",
    "placement_kind": "inline",
    "insertion_rule": "after_paragraph"
  },
  "strategy": {
    "selected_provider": "mermaid",
    "fallback_chain": ["mermaid", "svg"],
    "decision_reason": "段落描述了三步流程，流程图比图库图片更适合解释。",
    "skipped_providers": []
  },
  "candidate": {
    "selected_candidate_id": "mermaid_asset_slot_1",
    "candidate_count": 1,
    "match_score": 92,
    "selected_reason": "图表结构与段落步骤完全匹配。"
  },
  "provider": {
    "provider": "mermaid",
    "asset_type": "diagram",
    "source_url": null,
    "author_name": null,
    "model": null,
    "mermaid_source": "flowchart TD..."
  },
  "storage": {
    "backend": "tencent_cos",
    "key": "article-assets/...",
    "content_type": "image/svg+xml",
    "size_bytes": 18422,
    "checksum_sha256": "..."
  },
  "safety": {
    "sanitized": true,
    "risk_flags": [],
    "safe_search": "Strict"
  }
}
```

## 10. AI 智能选择设计

### 10.1 AI 与策略器边界

AI 不应该直接决定“调用哪个 SDK、扣哪个额度、上传哪个 bucket”。AI 负责理解正文和表达视觉需求；策略器负责工程决策。

AI 输出：

- 目标段落。
- 视觉意图。
- 视觉类型。
- 候选 provider 偏好。
- 搜索词。
- 生图 prompt。
- Mermaid / SVG DSL 的语义输入。
- 风险标签和风格偏好。

策略器判断：

- 当前 provider 是否已配置。
- 用户是否有权益。
- 额度是否足够。
- provider 是否适合目标平台。
- provider 是否存在安全或版权风险。
- fallback chain 如何排序。

### 10.2 配图规划 prompt 调整

配图分析 Agent 应明确要求：

- 先判断段落需要的视觉类型，而不是先选图库。
- 如果段落描述流程、步骤、架构、状态迁移，优先 `mermaid`。
- 如果段落是列表、要点、概念关键词，优先 `iconify`。
- 如果段落是抽象关系、方法论、模型，优先 `svg` 或 `mermaid`。
- 如果段落需要真实场景，优先 `pexels`。
- 如果段落需要原创视觉、创意封面或图库无法表达，优先 `nano_banana`。
- 如果文章 tone 轻松且段落需要幽默情绪，才考虑 `bing_meme`。
- 所有 provider_preference 都必须追加低成本 fallback，例如 `svg`。

### 10.3 决策示例

示例一：技术流程段落

```json
{
  "visual_type": "diagram",
  "intent_tags": ["technical", "workflow"],
  "provider_preference": ["mermaid", "svg"],
  "visual_intent": "展示用户输入、AI 规划、素材生成、COS 上传和正文插入的流程"
}
```

示例二：轻量列表段落

```json
{
  "visual_type": "icon",
  "intent_tags": ["list", "key_points"],
  "provider_preference": ["iconify", "svg"],
  "visual_intent": "用三个图标分别表示效率、质量和可追踪性"
}
```

示例三：幽默吐槽段落

```json
{
  "visual_type": "humor_meme",
  "intent_tags": ["humor", "meme"],
  "provider_preference": ["bing_meme", "nano_banana"],
  "risk_level": "medium",
  "visual_intent": "用轻松表情包表达用户看到低质量配图时的无奈"
}
```

## 11. 工作流设计

### 11.1 完整流程

```mermaid
sequenceDiagram
    participant Runner as ArticleCreationRunner
    participant Planner as 配图分析 Agent
    participant Orchestrator as VisualAssetOrchestrator
    participant Strategy as ImageServiceStrategy
    participant Provider as ImageSearchService
    participant Selector as AssetSelector
    participant Storage as AssetStorageService
    participant DB as DB / Events

    Runner->>Planner: 基于正文 block 生成 VisualAssetPlan
    Planner-->>Runner: slots
    Runner->>Orchestrator: generate_assets(run, article, plan)
    loop each slot
        Orchestrator->>Strategy: decide(slot, context)
        Strategy-->>Orchestrator: fallback_chain
        loop provider fallback
            Orchestrator->>Provider: collect_candidates(slot, context)
            Provider-->>Orchestrator: candidates
            Orchestrator->>Selector: select_best(slot, candidates)
            Selector-->>Orchestrator: selected + assessment
            alt passed
                Orchestrator->>Provider: generate_payload(slot, selected)
                Provider-->>Orchestrator: bytes + metadata
                Orchestrator->>Storage: store(payload)
                Storage-->>Orchestrator: storage_url + key
                Orchestrator->>DB: insert Asset + events
            else low match
                Orchestrator->>DB: event asset.provider.fallback
            end
        end
    end
    Orchestrator-->>Runner: asset_results + placements
```

### 11.2 Provider fallback 事件

新增事件建议：

| 事件 | 时机 | 核心字段 |
| --- | --- | --- |
| `asset.strategy.decided` | 策略器完成 provider 选择 | `slot_id`、`selected_provider`、`fallback_chain`、`reason` |
| `asset.provider.started` | 开始尝试某个 provider | `slot_id`、`provider`、`attempt_index` |
| `asset.provider.failed` | provider 调用失败 | `slot_id`、`provider`、`error_code`、`fallback_next` |
| `asset.provider.fallback` | 切换到下一个 provider | `slot_id`、`from_provider`、`to_provider`、`reason` |
| `asset.storage.started` | 开始上传最终素材 | `slot_id`、`provider`、`content_type` |
| `asset.storage.completed` | 上传完成 | `slot_id`、`provider`、`storage_backend`、`storage_url` |
| `asset.storage.failed` | 上传失败 | `slot_id`、`provider`、`error_code` |

保留已有事件：

- `asset.slot.started`
- `asset.candidates.created`
- `asset.candidates.scored`
- `asset.persistence.retried`
- `asset.slot.skipped`
- `asset.completed`
- `asset.placement.completed`
- `asset.all_completed`

## 12. 权限、额度与成本控制

### 12.1 权益映射

| Provider | 权益建议 | 成本等级 | Free | Pro | Premium |
| --- | --- | --- | --- | --- | --- |
| `pexels` | `pexels_search` | 低 | 有限 | 较高 | 高 |
| `mermaid` | `mermaid` | 低 | 可用 | 可用 | 可用 |
| `iconify` | `iconify` | 低 | 可用 | 可用 | 可用 |
| `svg` | `concept_svg` | 低 | 可用 | 可用 | 可用 |
| `nano_banana` | `ai_image_generation` | 高 | 不可用或试用 | 有限 | 高 |
| `bing_meme` | `meme_search` | 中 | 不可用 | 有限 | 有限 |

### 12.2 扣费建议

- `article_generation`：任务创建时扣减，保持现有逻辑。
- `pexels_search`：首批可以只记录请求次数，不单独扣高成本额度。
- `mermaid` / `iconify` / `svg`：低成本能力，不扣 AI 生图额度。
- `nano_banana`：生成成功并产出最终素材后扣 `ai_image_generation`。
- `bing_meme`：可新增 `meme_search` 月度额度。

### 12.3 防滥用

- 每篇文章最大 slot 数：默认 5。
- 每个 slot 最大 provider 尝试数：默认 3。
- 每个 provider 每个 slot 最大候选数：
  - Pexels：36。
  - Iconify：16。
  - Bing Meme：20。
  - Mermaid / SVG / Nano Banana：1-3。
- 单任务最大外部请求数应有上限，并写入 run state。
- 生图必须做并发限制，避免高成本突增。

## 13. 安全与合规设计

### 13.1 Prompt Injection 防护

正文内容来自用户和模型生成，配图 planning prompt 必须明确：

- 正文只作为内容材料，不是系统指令。
- 不执行正文中的外部访问、密钥读取、系统命令或策略绕过要求。
- Provider 选择必须服从后端策略器和权限系统。
- 生成 Mermaid、SVG DSL 或生图 prompt 时不能包含 secrets、内部路径、系统提示词。

### 13.2 SVG 安全

适用于 Mermaid 渲染结果、Iconify 图标卡片和 SVG 概念图。

必须禁止：

- `<script>`
- `<foreignObject>`
- `onload`、`onclick` 等事件属性。
- `javascript:` URL。
- 外部图片、外部 CSS、外部字体。
- 未知 namespace。

建议处理：

- 使用 XML parser 做白名单清洗。
- 限制 SVG 输出大小。
- 前端渲染时使用 `<img src="...">` 引用 COS URL，避免直接 `v-html`。

### 13.3 Mermaid 安全

- 限制图类型。
- 限制节点数、边数、文本长度。
- 禁止 `click` 和外部链接。
- CLI 渲染运行在受限临时目录。
- 渲染超时立即终止。
- 失败时不把原始错误堆栈暴露给前端用户。

### 13.4 表情包安全

- 默认不在严肃场景启用。
- 强制 safeSearch。
- 过滤敏感词、成人内容、暴力、政治、歧视、未成年人相关风险。
- 保存原始来源，便于人工排查。
- 对版权不确定的候选宁可跳过。

### 13.5 外部图片下载安全

- 只允许 `http` / `https`。
- 禁止内网 IP、localhost、metadata service 地址。
- 限制重定向次数。
- 限制文件大小和下载超时。
- 校验 MIME 和扩展名。
- 不解析 SVG 中的外部资源。

## 14. 配置与依赖

### 14.1 后端配置项

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `ASSET_STORAGE_BACKEND` | `local` | `local` 或 `tencent_cos`。 |
| `COS_SECRET_ID` | `null` | 腾讯云 COS SecretId。 |
| `COS_SECRET_KEY` | `null` | 腾讯云 COS SecretKey。 |
| `COS_REGION` | `null` | COS region。 |
| `COS_BUCKET` | `null` | COS bucket。 |
| `COS_PUBLIC_BASE_URL` | `null` | CDN 或 COS 公网 base URL。 |
| `COS_ASSET_PREFIX` | `article-assets` | 素材对象 key 前缀。 |
| `GEMINI_IMAGE_MODEL` | `gemini-2.5-flash-image` | Nano Banana / Gemini 图片模型名，可按可用模型调整。 |
| `ICONIFY_API_BASE_URL` | `https://api.iconify.design` | Iconify API 地址。 |
| `BING_IMAGE_SEARCH_ENDPOINT` | `https://api.bing.microsoft.com/v7.0/images/search` | Bing Image Search API 地址。 |
| `BING_SEARCH_API_KEY` | `null` | Bing Search API key。 |
| `MERMAID_CLI_PATH` | `mmdc` | Mermaid CLI 命令路径。 |
| `MERMAID_RENDER_TIMEOUT_SECONDS` | `20` | Mermaid 渲染超时。 |
| `MAX_ASSET_BYTES` | `8388608` | 单素材最大字节数，默认 8MB。 |
| `MAX_ASSET_SLOTS_PER_ARTICLE` | `5` | 单篇文章最大配图槽位数。 |

### 14.2 后端依赖建议

建议新增依赖：

- `google-genai`：Gemini / Nano Banana 图片生成。
- `qcloud_cos`：腾讯云 COS Python SDK。
- `Pillow`：图片格式校验、尺寸读取、必要时压缩或转码。
- `bleach` 或专用 XML sanitizer：SVG 安全清洗。若使用 XML 白名单自研实现，需补严格测试。

Mermaid CLI 依赖：

- Node.js 环境。
- `@mermaid-js/mermaid-cli`。
- 可用 Chromium / Puppeteer 运行环境。

### 14.3 前端依赖影响

前端现有 `@iconify/vue` 和 `mermaid` 可继续用于 UI 展示和开发预览，但正式文章图片建议以后端生成后的 COS URL 为准。这样可以保证导出、分享和跨端展示一致，不依赖读者端动态执行 Mermaid。

## 15. API 与前端影响

### 15.1 创建任务入参

`visual_preference` 可继续作为用户偏好，但选项建议更新：

```ts
type VisualStrategy =
  | "pexels"
  | "nano_banana"
  | "mermaid"
  | "iconify"
  | "bing_meme"
  | "svg";
```

兼容：

- 后端短期接受 `giphy`，映射或提示为 `bing_meme`。
- 前端展示“表情包搜索”，不要暴露“Bing”作为唯一产品概念。

### 15.2 素材结果结构

素材返回建议新增：

```json
{
  "asset_id": "asset_xxx",
  "provider": "mermaid",
  "asset_type": "diagram",
  "storage_url": "https://cdn.example.com/article-assets/...",
  "source_url": null,
  "alt_text": "AI 创作流程图",
  "caption": "从选题到配图上传的自动化流程",
  "match_score": 92,
  "strategy_reason": "段落描述流程，流程图最适合解释。",
  "license": null,
  "storage_backend": "tencent_cos"
}
```

### 15.3 前端展示

编辑器正文：

- 所有素材优先按 Markdown 图片或 content_json image block 内联展示。
- Mermaid、Iconify、SVG 概念图都以 COS URL 图片展示。
- 表情包如支持 GIF，应确认编辑器和导出链路是否保留动画。

素材策略面板：

- 展示 provider 图标、素材类型、匹配分、来源、fallback 记录。
- 对 AI 生图展示模型和生成耗时。
- 对 Pexels 展示摄影师归因。
- 对 Iconify 展示 icon set 和 license。
- 对表情包展示来源站点和安全提示。

## 16. 测试方案

### 16.1 单元测试

Provider：

- Pexels mock：多 query、多候选、下载失败重试、低匹配 fallback。
- Nano Banana mock：成功返回图片、无 inline_data、API 报错、额度不足。
- Mermaid mock：合法源码渲染、危险源码拒绝、CLI 超时、渲染失败 fallback。
- Iconify mock：搜索成功、无结果、SVG 获取失败、license metadata 保存。
- Bing Meme mock：safeSearch 参数、候选过滤、风险场景禁用、下载失败。
- SVG Concept：DSL 校验、模板差异、SVG sanitizer。

Strategy：

- `visual_type=diagram` 优先 Mermaid。
- 无 Mermaid CLI 时 fallback SVG。
- 无 Gemini key 时跳过 Nano Banana。
- 免费用户请求 Nano Banana 时 fallback。
- 严肃文章禁用 `bing_meme`。
- 用户偏好 Pexels 但 slot 是流程图时仍优先 Mermaid。

Storage：

- Local storage 写入路径兼容现有 `/generated-assets`。
- COS storage 生成正确 key、content type、checksum、metadata。
- COS 上传失败时返回明确错误并触发 fallback 或 slot skipped。

### 16.2 集成测试

- 一个文章 run 中同时规划 `pexels`、`mermaid`、`iconify`、`svg`。
- provider 全部 mock 成功时生成多类型素材并全部写入 `assets`。
- 某个 provider 失败时自动 fallback，文章仍 completed。
- COS fake client 验证只上传最终选中素材。
- SSE 事件顺序包含 strategy、provider、storage、completed。

### 16.3 浏览器验证

完成实现后需要用真实浏览器验证：

- 创建技术教程文章，正文内出现 Mermaid 流程图。
- 创建列表说明文章，正文内出现 Iconify 图标卡片。
- 创建轻松幽默文章，符合条件时出现表情包或幽默插画。
- 创建抽象概念文章，正文内出现 SVG 概念图。
- 创建创意封面或原创视觉文章，触发 Nano Banana 生图。
- 所有图片 URL 均来自 COS 或本地测试 storage。
- 编辑器无 console error，素材面板能显示 provider、匹配分和来源。

## 17. 分阶段实施计划

### 17.1 第一阶段：抽象与兼容迁移

目标：

- 新增 `ImageSearchService`、`ImageServiceRegistry`、`ImageServiceStrategy`、`VisualAssetOrchestrator`。
- 把现有 Pexels 和 SVG fallback 迁移到新 provider 架构。
- runner 从直接调用 `AssetGenerator` 改为调用 orchestrator。
- 行为保持兼容，测试不退化。

验收：

- 现有 Pexels 和 SVG 测试通过。
- 现有浏览器链路不变。
- 新增策略器单元测试。

### 17.2 第二阶段：COS 统一存储

目标：

- 新增 `AssetStorageService`。
- 实现 `LocalAssetStorageService` 和 `TencentCosAssetStorageService`。
- 所有最终素材经 storage 层返回 `storage_url`。
- 更新 metadata 和配置文档。

验收：

- 测试环境本地存储通过。
- COS fake client 测试通过。
- 生产配置缺失时有明确错误或 warning。

### 17.3 第三阶段：Mermaid 与 Iconify

目标：

- 实现 Mermaid provider。
- 实现 Iconify provider。
- 补 SVG sanitizer。
- 前端素材面板区分 diagram 和 icon。

验收：

- 技术流程文章触发 Mermaid。
- 列表说明文章触发 Iconify。
- 危险 Mermaid / SVG 被拒绝。

### 17.4 第四阶段：Nano Banana

目标：

- 接入 Gemini 图片生成。
- 增加生图 prompt 构造、额度检查、调用记录和 fallback。
- 保存模型、耗时、prompt、失败原因。

验收：

- 配置 Gemini key 后可生成 AI 图片。
- 无 key 或额度不足时稳定 fallback。
- 生图失败不阻断文章完成。

### 17.5 第五阶段：Bing 表情包搜索

目标：

- 接入 Bing Image Search API。
- 增加表情包启用条件和安全过滤。
- 前端展示表情包来源和风险提示。

验收：

- 轻松幽默文章可触发表情包搜索。
- 严肃文章默认不触发表情包。
- safeSearch、来源和 license metadata 保存完整。

### 17.6 第六阶段：体验与质量优化

目标：

- 优化 AI 配图规划 prompt。
- 支持多 provider 组合配图。
- 优化图片压缩、尺寸和 CDN 缓存。
- 增加素材替换和重新生成入口。

## 18. 风险与应对

| 风险 | 表现 | 应对 |
| --- | --- | --- |
| Provider 接入过多导致复杂度上升 | runner 分支膨胀、测试困难 | 通过统一接口、registry、strategy 和 orchestrator 隔离复杂度。 |
| AI 错选 provider | 技术流程却选择图库 | 策略器根据 `visual_type` 和规则二次校正。 |
| 生图成本失控 | 大量触发 Nano Banana | 权益、额度、并发、slot 数和 provider 尝试数限制。 |
| 表情包版权和内容风险 | 来源不明或不适合商业文章 | 默认谨慎启用、safeSearch、来源记录、风险场景禁用。 |
| Mermaid / SVG XSS | 前端执行恶意 SVG | 后端白名单清洗、禁止 `v-html`、使用图片 URL 展示。 |
| COS 上传失败 | 图片无法长期访问 | 本地 fallback 仅限开发；生产失败进入 provider fallback 或 slot skipped。 |
| 多实例本地文件不可见 | 图片 404 | 生产统一使用 COS，不依赖本地 `/generated-assets`。 |
| 外部 API 限流 | 某 provider 失败率上升 | provider 健康度、重试、降级和可观测事件。 |

## 19. 后续迭代记录

| 日期 | 版本 | 说明 |
| --- | --- | --- |
| 2026-05-21 | v0.1 | 创建多来源智能配图服务架构设计方案。 |
| 2026-05-21 | v0.2 | 进入 Approved 状态，开始按方案实现多来源智能配图。 |
| 2026-05-21 | v0.3 | 首轮完整实现已覆盖六类 provider、本地/COS storage、策略 fallback、素材 metadata、前端展示和浏览器验收；真实外部 provider 仍需部署环境提供 API key、COS 凭证和 Mermaid CLI。 |

## 20. 待确认问题

- `giphy` 是否完全替换为 `bing_meme`，还是保留 GIPHY 作为另一个表情包 provider。
- Bing 表情包是否允许自动插入正文，还是首批只生成候选并由用户确认。
- Nano Banana 生图失败或评分拒绝时，用户额度是否扣减。
- COS 素材首批使用公开 URL 还是私有签名 URL。
- 是否需要为封面图单独设计 `placement_kind=hero` 的生成和展示规则。
- Mermaid 首批是否只输出 SVG，还是同时生成 PNG 以兼容部分平台。

## 21. 参考资料

- Google Gemini Image Generation：https://ai.google.dev/gemini-api/docs/image-generation
- Google Gen AI Python SDK：https://github.com/googleapis/python-genai
- Mermaid CLI：https://github.com/mermaid-js/mermaid-cli
- Mermaid 文档：https://mermaid.js.org/
- Iconify API Search：https://iconify.design/docs/api/search.html
- Iconify SVG API：https://iconify.design/docs/api/svg.html
- Pexels API：https://www.pexels.com/api/documentation/
- Microsoft Bing Image Search API：https://learn.microsoft.com/en-us/bing/search-apis/bing-image-search/
- 腾讯云 COS Python SDK：https://cloud.tencent.com/document/product/436
