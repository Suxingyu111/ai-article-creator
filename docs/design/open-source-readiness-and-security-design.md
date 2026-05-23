# 开源就绪与安全治理设计方案

## 文档状态

- 状态：Approved
- 适用项目：AI 图文创作平台
- 适用范围：开源前敏感信息审查、仓库安全基线、供应链安全、GitHub 安全功能、贡献者协作流程、发布前验收清单
- 创建日期：2026-05-24
- 负责人：Codex
- 关联文档：
  - `README.md`
  - `backend/.env.example`
  - `frontend/.env.example`
  - `docs/design/agent-execution-log-and-metrics-design.md`
  - `docs/design/stripe-payment-integration-design.md`
  - `docs/status/ai-core-creation-implementation-status.md`

## 版本记录

| 版本 | 日期 | 状态 | 说明 |
| --- | --- | --- | --- |
| v0.1 | 2026-05-24 | Review | 基于当前仓库安全审查、联网搜索和 Context7 查询结果，形成开源前安全治理与工程完善方案。 |
| v0.2 | 2026-05-24 | Approved | 用户明确要求按当前方案完整开发实现；实现决策采用 Apache-2.0、默认关闭高风险日志、移除表单预填、补齐 CI、安全扫描、CodeQL、Scorecard、SBOM 和社区协作文件。 |

## 1. 背景

AI 图文创作平台已经具备较完整的前后端业务闭环，包含用户系统、文章创作、AI 智能体编排、多来源配图、会员权益、Stripe 支付、管理后台和智能体执行日志等能力。项目准备开源后，仓库会暴露给外部贡献者、部署者和安全研究者，因此需要在正式公开前完成系统化检查，避免以下风险：

- 个人本地配置、真实密钥、测试数据库、云存储凭据或支付密钥被误提交。
- README、`.env.example`、测试代码或历史提交中包含可复用的敏感信息。
- 依赖、CI、GitHub Actions 或发布流程缺少安全基线。
- 贡献者缺少明确的许可证、漏洞报告、贡献流程和行为准则。
- 开源用户按文档部署时误把开发默认值用于生产环境。
- AI prompt、用户内容、图片素材、支付和日志相关能力在隐私与合规上缺少边界说明。

本方案的目标不是一次性“证明绝对安全”，而是建立一套可重复执行的开源前安全治理流程，让项目在公开、接收贡献和持续发布时有清晰边界。

## 2. 当前审查结论

### 2.1 已执行检查

本次已对当前仓库执行以下检查：

| 检查项 | 命令或方式 | 结果 |
| --- | --- | --- |
| Git 工作区状态 | `git status --short --untracked-files=all` | 当前工作区干净。 |
| Git 已跟踪文件列表 | `git ls-files` | 未发现 `.env`、`.env.local`、`node_modules`、`.venv`、缓存、生成素材等本地文件被跟踪。 |
| 忽略规则 | `git check-ignore -v backend/.env frontend/.env.local` | `backend/.env` 被根 `.gitignore` 忽略；`frontend/.env.local` 被 `frontend/.gitignore` 忽略。 |
| 高信号密钥扫描 | 对已跟踪文件扫描 AWS、GitHub、Stripe、Slack、Google API key、私钥等特征 | 未发现真实密钥、token、私钥或 webhook secret。 |
| 关键词扫描 | 对 `API_KEY`、`SECRET`、`TOKEN`、`PASSWORD` 等关键词扫描 | 命中均为变量名、占位符、测试值或文档示例。 |
| Git 历史扫描 | `git log --all -G ...` | 未发现真实密钥特征；命中为 `.env.example`、README 和测试中的占位符。 |
| 本机路径扫描 | 扫描 `/Users/...`、Windows 用户目录和 SSH 公钥/私钥特征 | 未发现已跟踪文件包含个人本机路径或 SSH 私钥。 |
| 前端依赖审计 | `npm audit --prefix frontend --audit-level=moderate` | `found 0 vulnerabilities`。 |
| 前端生产依赖审计 | `npm audit --prefix frontend --audit-level=moderate --omit=dev` | `found 0 vulnerabilities`。 |

### 2.2 当前判断

基于上述检查，当前 Git 已跟踪文件与历史提交中未发现以下高危问题：

- 真实 OpenAI、DeepSeek、Gemini、Stripe、Pexels、Unsplash、Pixabay、Tencent COS、S3、GitHub、Slack 或云厂商密钥。
- `sk_live_...`、`whsec_...`、`ghp_...`、`github_pat_...`、`AKIA...` 等可直接滥用的常见凭据。
- 私钥块，例如 `-----BEGIN PRIVATE KEY-----`。
- 被 Git 跟踪的真实 `.env` 或 `.env.local`。
- 被 Git 跟踪的本地数据库、SQLite 文件、虚拟环境、构建产物、生成素材目录。
- 个人本机绝对路径。

### 2.3 不能直接下结论的范围

本次审查不应被理解为“项目没有任何安全隐患”。仍需注意：

- 当前本地没有 `gitleaks`、`trufflehog`、`detect-secrets` 等专用工具，最终开源前仍需使用专业 secret scanner 做全历史扫描。
- 本次只审查当前仓库文件，不审查未来 GitHub 仓库设置、组织权限、云资源权限、部署环境变量和 Stripe Dashboard 配置。
- `README.md`、`.env.example` 和测试中存在占位符、测试密码和示例 webhook secret，这些不是泄密，但需要在文档中明确它们不可用于生产。
- 开源发布后，外部贡献者可能提交新的配置、日志或截图，需要用 CI 和仓库规则持续防护。

## 3. 外部依据

本方案基于 Context7 查询和联网资料，重点参考以下公开资料：

| 来源 | 关键依据 |
| --- | --- |
| GitHub Docs Secret Scanning | GitHub 支持对仓库中的已知 secret 类型做扫描，并可结合 push protection 阻止密钥进入仓库。 |
| GitHub Docs Security Policy | GitHub 支持通过 `SECURITY.md` 声明漏洞报告方式和受支持版本。 |
| GitHub Docs Dependabot | Dependabot alerts 和 version updates 可帮助持续发现与修复依赖漏洞。 |
| GitHub Docs CodeQL | Code scanning 可通过 CodeQL 或第三方工具持续发现代码级安全问题。 |
| GitHub Actions 安全文档 | Actions 推荐固定到完整 commit SHA；secret 应通过 GitHub Secrets 注入并谨慎传递给 shell。 |
| OpenSSF Scorecard | Scorecard 用自动化检查衡量开源项目的分支保护、依赖、CI、token 权限、危险工作流等安全实践。 |
| OpenSSF Best Practices Badge | Best Practices Badge 提供开源项目在许可证、文档、质量、安全、贡献流程上的成熟度检查。 |

参考链接：

- GitHub Secret Scanning：https://docs.github.com/en/code-security/secret-scanning
- GitHub Security Policy：https://docs.github.com/en/code-security/getting-started/adding-a-security-policy-to-your-repository
- GitHub Dependabot：https://docs.github.com/en/code-security/dependabot
- GitHub CodeQL：https://docs.github.com/en/code-security/code-scanning
- GitHub Actions Secrets：https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
- GitHub Actions Pinning：https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/find-and-customize-actions
- OpenSSF Scorecard：https://github.com/ossf/scorecard
- OpenSSF Best Practices：https://www.bestpractices.dev/

## 4. 目标与非目标

### 4.1 目标

- 确保开源仓库不包含个人配置、真实密钥、本地数据库、构建产物和生成内容。
- 建立可重复执行的 secret scanning、依赖审计、代码扫描和 CI 验证流程。
- 补齐开源项目必需的许可证、安全策略、贡献指南、行为准则和发布记录。
- 收紧生产部署默认值，避免开源用户误用开发配置。
- 明确 AI、支付、用户数据、素材来源和执行日志相关的隐私与安全边界。
- 让项目达到“可公开、可贡献、可持续维护”的基础开源标准。

### 4.2 非目标

首批不包含以下内容：

- 不承诺完成正式渗透测试或第三方安全认证。
- 不处理云账号、Stripe Dashboard、域名、CDN、对象存储 bucket 的真实权限配置。
- 不设计商业许可证双授权策略，除非后续明确选择。
- 不完成生产级运维体系，例如 WAF、SIEM、集中日志、告警值班和灾备演练。
- 不审查所有第三方图片 provider 的完整法律条款，只在 README 中明确素材版权和使用风险提示。

## 5. 开源前安全基线

### 5.1 敏感信息治理

| 项目 | 当前状态 | 设计要求 | 优先级 |
| --- | --- | --- | --- |
| `.env` 文件 | `backend/.env` 未跟踪，已被忽略 | 保持只提交 `.env.example`，真实 `.env` 禁止进入 Git | P0 |
| 前端本地变量 | `frontend/.env.local` 未跟踪，已被忽略 | 保持 `*.local` 忽略规则，不在前端存放服务端密钥 | P0 |
| 密钥占位符 | `.env.example` 使用空值或说明文字 | 所有示例只能使用空值、`<your_key>` 或明显 mock 值 | P0 |
| Git 历史 | 未发现真实密钥特征 | 开源前使用 `gitleaks detect --redact --source .` 做全历史扫描 | P0 |
| CI 阻断 | 当前未配置 | PR 和 push 必须跑 secret scanner | P0 |
| GitHub 设置 | 当前未配置 | 启用 secret scanning、push protection、Dependabot alerts | P0 |

### 5.2 仓库文件边界

允许提交：

- 源码、迁移脚本、测试、文档、`.env.example`。
- 锁文件，例如 `package-lock.json`。
- 小型测试 fixture、非敏感评测数据。

禁止提交：

- `.env`、`.env.local`、真实部署配置。
- 数据库文件、生产导出、用户上传、生成素材。
- 云厂商凭据、Stripe secret、OAuth client secret、API key。
- 本机路径、IDE 私有配置、临时调试日志。
- `node_modules`、`.venv`、缓存、构建产物。

### 5.3 应用默认值治理

当前存在一些便于本地开发的默认值。开源前需要区分“本地开发默认值”和“生产建议值”：

| 配置或代码 | 当前情况 | 实现决策 |
| --- | --- | --- |
| `ADMIN_MEMBERSHIP_BYPASS_ENABLED` | 已默认 `false` | 本地 demo 或运营补偿需要显式开启。 |
| `COOKIE_SECURE` | 默认 `false` | 保持本地默认，但 README 强调生产 HTTPS 必须 `true`。 |
| `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED` | 已默认 `false` | 生产需按隐私策略显式开启。 |
| `AGENT_EXECUTION_LOG_PROMPT_ENABLED` | 已默认 `false` | 生产需按隐私策略显式开启。 |
| `AuthView.vue` 示例邮箱和密码 | 已移除预填 | 登录、注册表单默认空值，不内置 demo 账号。 |
| `BOOTSTRAP_ADMIN_EMAIL` | 默认 `admin@example.com` | 保持示例值，但生产必须配置真实管理员邮箱或禁用 bootstrap。 |

## 6. 供应链与 CI 安全设计

### 6.1 GitHub Actions 工作流

新增 `.github/workflows/ci.yml`，覆盖：

- 后端 Ruff：
  - `cd backend`
  - 安装 dev 依赖
  - `ruff check app tests`
- 后端测试：
  - `python -m pytest`
- 前端安装：
  - `npm ci --prefix frontend`
- 前端测试：
  - `npm run test:unit --prefix frontend`
- 前端构建：
  - `npm run build --prefix frontend`
- 前端依赖审计：
  - `npm audit --prefix frontend --audit-level=moderate`

工作流安全要求：

- 默认设置最小权限：

```yaml
permissions:
  contents: read
```

- 不在 PR 工作流中使用 `pull_request_target` 运行不可信代码。
- 不把 GitHub secrets 暴露给来自 fork 的 PR。
- 第三方 action 在 P1 阶段固定到完整 commit SHA。

### 6.2 Secret scanning 工作流

新增 `.github/workflows/secret-scan.yml`：

- 使用 `gitleaks` 对 PR 和主分支 push 执行扫描。
- 默认使用 `--redact` 输出，避免 CI 日志二次泄露。
- 对 `.env.example` 中的空值、mock 值和文档占位符建立 allowlist。

同时新增 `.gitleaks.toml`：

- 排除 `frontend/package-lock.json` 中的普通依赖 metadata 误报。
- 允许 `sk_test_mock`、`whsec_mock`、`correct-horse-battery-staple` 等测试值。
- 不允许 `sk_live_`、`whsec_`、`ghp_`、`github_pat_`、`AKIA`、私钥块进入仓库。

### 6.3 Dependabot

新增 `.github/dependabot.yml`：

| Ecosystem | 路径 | 频率 |
| --- | --- | --- |
| `npm` | `/frontend` | weekly |
| `github-actions` | `/` | weekly |
| `pip` 或后续 `uv` | `/backend` | weekly |

Python 当前使用 `pyproject.toml` 管理依赖，后续建议引入锁文件或明确使用 `uv`，方便 Dependabot 和 `pip-audit` 形成稳定结果。

### 6.4 Code scanning

P1 阶段接入 CodeQL：

- Python 分析后端业务逻辑、认证、支付、文件处理和外部请求。
- JavaScript/TypeScript 分析前端 XSS、危险 DOM API 和构建脚本风险。

后续可补充 Semgrep 规则，重点覆盖：

- SSRF。
- XSS。
- 命令执行。
- 不安全反序列化。
- 日志泄露敏感信息。
- Stripe webhook 签名绕过。
- 管理员权限绕过。

## 7. 开源协作文件设计

### 7.1 `LICENSE`

本项目已选择 Apache-2.0，兼顾商业友好、社区采用和专利授权。早期候选如下：

| 许可证 | 适用倾向 | 影响 |
| --- | --- | --- |
| MIT | 最大化采用和二次开发 | 商业使用友好，约束最少。 |
| Apache-2.0 | 商业友好且包含专利授权 | 更适合公司或长期维护项目。 |
| AGPL-3.0 | 希望网络服务修改也回馈社区 | 对商业 SaaS 使用约束更强。 |

选择 Apache-2.0 后，仓库根目录必须保留完整 `LICENSE` 文件，贡献默认按同一许可证提交。

### 7.2 `SECURITY.md`

内容至少包含：

- 支持版本。
- 漏洞报告渠道。
- 不要公开 issue 披露未修复漏洞。
- 预期响应时间。
- 安全边界，例如本项目不托管用户密钥、不处理银行卡明文。
- 密钥泄露处置建议：立即撤销、轮换、检查调用日志、清理历史。

### 7.3 `CONTRIBUTING.md`

内容至少包含：

- 本地环境准备。
- 后端、前端启动方式。
- 测试命令。
- 文档更新规则。
- PR 要求。
- 敏感信息禁止提交说明。
- 安全相关变更的额外审查要求。

### 7.4 `CODE_OF_CONDUCT.md`

建议采用 Contributor Covenant，降低外部贡献协作摩擦。

### 7.5 `CHANGELOG.md`

用于记录版本变化，建议采用 Keep a Changelog 风格：

- `Added`
- `Changed`
- `Fixed`
- `Security`

开源后每次发布都必须更新。

### 7.6 `CODEOWNERS`

建议为高风险路径配置代码所有者：

```text
/.github/workflows/ @maintainer
/backend/app/core/ @maintainer
/backend/app/api/deps.py @maintainer
/backend/app/api/routes/auth.py @maintainer
/backend/app/api/routes/billing.py @maintainer
/backend/app/services/auth.py @maintainer
/backend/app/services/billing.py @maintainer
/backend/app/services/membership.py @maintainer
/backend/app/services/agent_execution_logs.py @maintainer
/backend/app/services/images/ @maintainer
/frontend/src/api/ @maintainer
/docs/api/ @maintainer
```

实际用户名需要在创建 GitHub 仓库后替换。

## 8. 隐私、AI 与内容安全边界

### 8.1 用户数据

README 和部署文档需要明确：

- 用户文章、prompt、素材和智能体日志可能包含用户输入内容。
- 生产部署者需要自行承担隐私政策、数据留存和删除机制责任。
- 不建议在生产环境默认记录完整 prompt 和 payload。

### 8.2 AI prompt 与日志

当前 `AgentLogPayloadSanitizer` 已对敏感 key 和常见 token pattern 做脱敏，并对 payload 与 prompt 做大小限制。开源前建议：

- 在 README 中说明日志脱敏不是法律意义上的匿名化。
- 生产默认关闭 `AGENT_EXECUTION_LOG_PROMPT_ENABLED` 或只保存摘要。
- 对包含 `password`、`secret`、`token`、`authorization`、`cookie`、`csrf`、`stripe` 等 key 的数据保持强制脱敏。
- 后续补充测试覆盖 URL query 中的 `api_key`、`token`、`signature` 脱敏。

### 8.3 图片与素材版权

多来源图片 provider 包含 Pexels、Unsplash、Pixabay、Openverse、GIPHY、Imgflip、Bing、Mermaid、Iconify、AI 生图和 SVG fallback。开源文档需要说明：

- 不同 provider 的授权条款不同。
- 开源项目不保证第三方素材可用于所有商业场景。
- 生产部署者应根据自身业务开启 provider，并保留素材来源、作者、授权信息。
- AI 生图和搜索图像需要遵守对应平台条款与当地法律。

### 8.4 支付与会员

Stripe 相关文档需要强调：

- 不在仓库中提交 `STRIPE_SECRET_KEY`、`STRIPE_WEBHOOK_SECRET`。
- Webhook 履约必须依赖签名验证。
- 生产使用 live key 前必须先在 test mode 完整验证。
- 支付事实来源是 Stripe，内部会员状态由 webhook 同步。

## 9. 分阶段落地计划

### 9.1 P0：公开前必须完成

- 新增 `LICENSE`。
- 新增 `SECURITY.md`。
- 新增 `.gitleaks.toml`。
- 新增 GitHub Actions CI。
- 新增 secret scanning 工作流。
- 新增 Dependabot 配置。
- 移除前端登录/注册表单默认邮箱和密码，或改为显式 demo 模式。
- 将 `ADMIN_MEMBERSHIP_BYPASS_ENABLED` 默认值改为 `false`。
- 明确生产日志配置建议，避免默认保存完整 prompt/payload。
- 使用专业工具执行全历史 secret scan。
- README 增加开源安全自检章节。

### 9.2 P1：公开后第一轮强化

- 新增 `CONTRIBUTING.md`。
- 新增 `CODE_OF_CONDUCT.md`。
- 新增 `CHANGELOG.md`。
- 新增 `CODEOWNERS`。
- 接入 CodeQL。
- 引入 Python 依赖审计，例如 `pip-audit`。
- 第三方 GitHub Actions 固定到完整 commit SHA。
- 配置分支保护：必须通过 CI、secret scan 和 review 后才能合并。
- 增加 OpenSSF Scorecard 工作流或定期人工检查。

### 9.3 P2：长期治理

- 申请 OpenSSF Best Practices Badge。
- 增加 SBOM 生成。
- 建立 release checklist。
- 建立安全公告和漏洞修复流程。
- 对 AI 输出安全、素材版权和数据留存做专项文档。
- 定期复查依赖、CI 权限、GitHub App 权限和 repository settings。

## 10. 验收标准

开源前至少满足：

- `git status --short --untracked-files=all` 输出为空或仅包含明确计划提交的文件。
- `git ls-files` 中不包含 `.env`、`.env.local`、数据库文件、生成素材、虚拟环境和构建产物。
- `gitleaks detect --redact --source .` 通过。
- 后端 `ruff check app tests` 通过。
- 后端 `python -m pytest` 通过。
- 前端 `npm run test:unit` 通过。
- 前端 `npm run build` 通过。
- `npm audit --prefix frontend --audit-level=moderate` 通过。
- `LICENSE`、`SECURITY.md`、`.env.example`、README 开源章节齐备。
- GitHub 仓库启用 secret scanning、push protection、Dependabot alerts。
- 所有生产密钥只存在于部署平台 secret store 或 GitHub Secrets，不存在仓库文件和 CI 日志。

## 11. 风险与缓解

| 风险 | 影响 | 缓解措施 |
| --- | --- | --- |
| 历史提交曾短暂包含密钥 | 即使后来删除，公开后仍可能被检索 | 使用全历史 secret scanner；如发现真实密钥，立即撤销并考虑重写历史。 |
| `.env.example` 被误填真实值 | 真实密钥随模板提交 | CI secret scan 阻断；README 明确真实值只写 `.env`。 |
| 外部贡献者提交敏感日志或截图 | 泄露部署信息或用户数据 | PR 模板和 CI 扫描；维护者 review 高风险文件。 |
| GitHub Actions 使用过大权限 | PR 可滥用 token 或 secrets | 默认 `contents: read`；避免 `pull_request_target` 运行不可信代码。 |
| 生产误用本地默认值 | Cookie、安全日志、管理员绕过配置不符合生产要求 | README 和 `.env.example` 标注生产要求；收紧高风险默认值。 |
| AI 日志保存用户隐私 | prompt 和 payload 可能包含敏感内容 | 默认关闭或限制日志；脱敏、截断和访问权限控制。 |
| 第三方图片授权不清 | 用户误用素材引发版权风险 | 保存来源 metadata；文档明确部署者和用户需遵守 provider 条款。 |

## 12. 已决策与外部待办

- 已选择 Apache-2.0。
- 已在仓库中加入 CodeQL 工作流。
- `AGENT_EXECUTION_LOG_PROMPT_ENABLED` 与 `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED` 已默认 `false`。
- 前端表单已彻底移除默认测试账号预填。
- 已加入 Dependabot Python 依赖更新；是否引入 `uv.lock` 留作后续依赖管理优化。
- 已加入 OpenSSF Scorecard 工作流；OpenSSF Best Practices Badge 需要公开仓库稳定后人工申请。
- GitHub secret scanning、push protection、Dependabot alerts 和 branch protection 需要在 GitHub 仓库设置中手动开启。

## 13. 推荐实施顺序

1. 确认许可证。
2. 补齐 `LICENSE`、`SECURITY.md`、`.gitleaks.toml`、CI、secret scan 和 Dependabot。
3. 收紧高风险默认值，移除前端预填测试账号。
4. 更新 README 的开源、安全和生产部署章节。
5. 执行完整验证命令和全历史 secret scan。
6. 创建 GitHub 仓库后启用 secret scanning、push protection、Dependabot alerts、branch protection。
7. 公开仓库前做一次人工最终审查。
