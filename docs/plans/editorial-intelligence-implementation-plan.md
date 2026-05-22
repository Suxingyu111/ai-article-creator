# Editorial Intelligence Layer 全量实现计划

## 文档状态

- 状态：Approved for Implementation
- 关联设计：`docs/design/article-editorial-intelligence-layer-design.md`
- 创建日期：2026-05-22
- 执行范围：后端 editorial 增强层、图片 vision 校验、SSE 可观测事件、前端质量展示、API/状态文档、自动化测试和浏览器验收

## 1. 实现原则

- 保持现有 5 个用户可见智能体不变，不新增用户可见第 6 个智能体。
- 首期不迁移 LangGraph，继续集成在 `ArticleCreationRunner`，符合设计文档“首期不全量迁移”的约束。
- 不新增数据库表，所有 editorial 中间态先写入 `ArticleRun.state_json`。
- 新增事件必须向后兼容，原有 `run.completed` 仍保持终止事件。
- 质量门以可解释评分、修复建议和阻断规则为核心；低风险问题不阻断，高风险事实、授权和安全问题保留阻断能力。
- 先补自动化测试，再实现生产代码。

## 2. 后端任务

### 2.1 Schema 与配置

- 新增 `backend/app/ai/editorial_schemas.py`：
  - `EditorialBrief`
  - `ReaderJourneyPlan`
  - `EditorialQualityReport`
  - `SectionQualityReport`
  - `ClaimLedger`
  - `VisualNarrativeReport`
  - `VisionQualityResult`
  - `FinalEditorialQualityReport`
  - `RepairHistoryItem`
- 扩展 `Settings`：
  - `EDITORIAL_INTELLIGENCE_ENABLED`
  - `EDITORIAL_QUALITY_GATE_ENABLED`
  - `EDITORIAL_MAX_REPAIR_ATTEMPTS`
  - `EDITORIAL_CLAIM_CHECK_ENABLED`
  - `EDITORIAL_VISION_CHECK_ENABLED`
  - `EDITORIAL_MIN_FINAL_SCORE`
  - `EDITORIAL_PROMPT_VERSION`
  - `EDITORIAL_EVAL_MODE`

### 2.2 Editorial 服务

- 新增 `backend/app/services/editorial/planner.py`：
  - 从 `run.input_json` 构造 `EditorialBrief`。
  - 构造读者旅程和叙事节奏。
- 新增 `backend/app/services/editorial/quality.py`：
  - `TitleQualityGate`
  - `OutlineQualityGate`
  - `BodyQualityGate`
  - `FinalEditorialQualityGate`
  - `RepairPolicy`
- 新增 `backend/app/services/editorial/claims.py`：
  - 提取数字、年份、百分比、政策、医学、法律、金融、绝对化表达等高风险 claim。
  - 给出 `verified`、`needs_source`、`downgraded`、`removed` 等处理建议。
- 新增 `backend/app/services/editorial/visuals.py`：
  - 给 slot 补 `story_role`、`reader_effect`、`caption_strategy`、`vision_check_required`。
  - 校验锚点、图片密度、泛图库风险和 caption 关系。
- 新增 `backend/app/services/editorial/evals.py`：
  - 提供本地 eval case 加载和确定性评分接口。

### 2.3 Runner 集成

- 标题前创建 `editorial_brief` 和 `reader_journey_plan`，发布 `editorial.brief.created`。
- 标题后执行 `TitleQualityGate`，发布 `editorial.title.checked`。
- 大纲后执行 `OutlineQualityGate`，发布 `editorial.outline.checked`。
- 正文每节和全文后执行 `BodyQualityGate`，发布 `editorial.body.section.checked`。
- 正文后执行 `ClaimLedgerBuilder` 和 claim 检查，发布 `editorial.claims.created`、`editorial.claims.checked`。
- 配图计划后执行 `VisualNarrativeGate`，发布 `editorial.visual.plan.checked`。
- 图片入库前后执行 `VisionQualityGate`，发布 `asset.vision.checked`，并写入 `assets.metadata_json.quality_gate.vision`。
- 版本落库前执行 `FinalEditorialQualityGate`，发布 `editorial.final.checked`。

## 3. 前端任务

- 扩展 `ArticleRunEvent` 消费，记录 editorial 质量事件。
- 新增 `EditorialQualityPanel.vue`：
  - 展示总纲、标题质量、大纲质量、正文质量、ClaimLedger、配图叙事、Vision 检查、最终分。
  - 保持为工作台右侧信息面板，不改变主流程。
- `WorkspaceView.vue` 接入质量面板。
- `AgentTimeline.vue` 保持 5 个智能体展示，同时事件 feed 能看到新增 editorial 事件。
- `AssetStrategyPanel.vue` 展示 vision 校验结论。

## 4. 文档任务

- 更新 `docs/api/ai-core-creation-api.md`：
  - 补充新增 SSE 事件和 payload。
  - 补充 `state_json` 关键字段说明。
- 更新 `docs/status/ai-core-creation-implementation-status.md`：
  - 记录本轮已完成范围、涉及模块、验证方式和剩余限制。
- 更新设计文档版本记录：
  - 标记 v0.2 实现落地情况。

## 5. 自动化测试

- 后端：
  - `backend/tests/test_editorial_intelligence.py`
  - 更新 `backend/tests/test_article_generation_workflow.py`
  - 更新 `backend/tests/test_article_visual_orchestration.py`
- 前端：
  - `frontend/src/components/EditorialQualityPanel.test.ts`
  - 更新 `frontend/src/stores/articleRuns.test.ts`
  - 更新 `frontend/src/components/AssetStrategyPanel.test.ts`

## 6. 验证命令

- `backend/.venv/bin/python -m pytest backend/tests/test_editorial_intelligence.py backend/tests/test_article_generation_workflow.py backend/tests/test_article_visual_orchestration.py`
- `cd frontend && npm run test:unit -- --run src/components/EditorialQualityPanel.test.ts src/stores/articleRuns.test.ts src/components/AssetStrategyPanel.test.ts`
- `cd frontend && npm run build`
- 启动后端和前端本地服务，使用浏览器完成一次创建文章、事件流、质量面板和最终文章查看，并保存截图到 `output/playwright/editorial-intelligence/`。

## 7. 完成标准

- 设计文档中首期可落地的功能均有代码实现。
- 新增质量报告进入 `run.state_json`。
- 新增 SSE 事件可被前端消费和展示。
- 图片结果包含现有质量门与 vision 校验 metadata。
- 后端、前端测试通过。
- 浏览器截图能证明工作台质量面板、事件流和生成结果正常。
