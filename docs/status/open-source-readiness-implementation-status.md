# 开源就绪与安全治理实现状态

## 文档状态

- 状态：Ready for Human QA
- 适用项目：AI 图文创作平台
- 更新时间：2026-05-24
- 关联设计：`docs/design/open-source-readiness-and-security-design.md`

## 已完成范围

- 新增 Apache-2.0 `LICENSE`。
- 新增 `SECURITY.md`、`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`CHANGELOG.md`。
- 新增 `.gitleaks.toml`，为测试值和文档占位符建立 allowlist。
- 新增 GitHub Actions：
  - `ci.yml`：后端 Ruff、后端测试、前端测试、前端构建、npm audit。
  - `secret-scan.yml`：gitleaks secret scan。
  - `codeql.yml`：Python 和 JavaScript/TypeScript CodeQL。
  - `dependency-review.yml`：PR 依赖审查。
  - `scorecard.yml`：OpenSSF Scorecard。
  - `sbom.yml`：发布或手动触发生成 SPDX JSON SBOM。
- 新增 `.github/dependabot.yml`，覆盖 frontend npm、backend Python 和 GitHub Actions。
- 新增 `.github/CODEOWNERS` 和 PR 模板；高风险路径默认由 `@Suxingyu111` 维护。
- 新增 `docs/process/release-checklist.md`。
- 收紧后端开源安全默认值：
  - `ADMIN_MEMBERSHIP_BYPASS_ENABLED=false`。
  - `AGENT_EXECUTION_LOG_PAYLOAD_ENABLED=false`。
  - `AGENT_EXECUTION_LOG_PROMPT_ENABLED=false`。
- 前端登录和注册表单默认不再预填测试邮箱、测试密码或示例昵称。
- README 和后端 README 已同步开源安全说明、文档索引和配置默认值。

## 重要业务约束

- 真实密钥只能写入本地 `.env`、部署平台 secret store 或 GitHub Secrets。
- 前端 `VITE_` 环境变量会暴露给浏览器，禁止放入服务端密钥。
- 智能体 prompt 和 payload 日志默认关闭；生产如需开启，必须按隐私政策控制访问与留存。
- 管理员额度绕过默认关闭；如需运营补偿或 demo，应显式配置开启。
- GitHub Actions 默认最小权限，并避免使用 `pull_request_target` 执行不可信 PR 代码。

## 已执行验证

- 后端定向测试：`cd backend && .venv/bin/python -m pytest tests/test_runtime_dependencies.py -q`，3 passed。
- 前端定向测试：`npm run test:unit --prefix frontend -- src/views/AuthView.test.ts`，3 passed。
- 后端 Ruff：`cd backend && .venv/bin/ruff check app tests`，All checks passed。
- 后端全量测试：`cd backend && .venv/bin/python -m pytest`，122 passed。
- 前端全量测试：`npm run test:unit --prefix frontend`，21 files / 66 tests passed。
- 前端构建：`npm run build --prefix frontend`，通过。
- 前端依赖审计：`npm audit --prefix frontend --audit-level=moderate`，found 0 vulnerabilities。
- YAML 解析：`.github/dependabot.yml` 和 `.github/workflows/*.yml` 均可解析。
- Git diff 空白检查：`git diff --check` 通过。
- 密钥高信号扫描：未发现常见真实 secret pattern、私钥或个人本机路径。
- gitleaks 全历史扫描：`go run github.com/zricethezav/gitleaks/v8@latest detect --redact --source . --config .gitleaks.toml`，23 commits scanned，no leaks found。

## 未完成与下一步

- GitHub 仓库创建后，需要在仓库设置中手动开启 secret scanning、push protection、Dependabot alerts 和 branch protection。
- 如需申请 OpenSSF Best Practices Badge，需要在公开仓库稳定后填写项目资料并逐项自评。
