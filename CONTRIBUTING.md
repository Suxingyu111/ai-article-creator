# 贡献指南

感谢你关注 AI 图文创作平台。本项目包含前端、后端、AI 编排、支付、会员、素材和安全治理能力，提交变更前请先阅读相关设计文档和状态文档。

## 本地准备

后端：

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env
```

前端：

```bash
cd frontend
npm install
cp .env.example .env.local
```

真实密钥只能写入本地 `.env` 或部署平台 secret store，不要提交到 Git。

## 常用验证

后端：

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m pytest
```

前端：

```bash
npm run test:unit --prefix frontend
npm run build --prefix frontend
npm audit --prefix frontend --audit-level=moderate
```

安全：

```bash
gitleaks detect --redact --source .
```

## 文档要求

- 后端接口、字段、权限、错误响应变化必须更新 `docs/api/`。
- 用户可见功能或独立开发批次完成后必须更新 `docs/status/`。
- 架构、安全、支付、AI 编排、会员权益等跨模块变更应更新 `docs/design/`。
- README、环境变量模板和部署说明必须与实际行为保持一致。

## PR 要求

PR 描述建议包含：

- 变更目的。
- 主要改动点。
- 影响范围。
- 数据库迁移说明。
- API 文档和状态文档更新情况。
- 已执行的验证命令和结果。
- 已知限制和后续建议。

合并前请确认：

- 没有提交 `.env`、真实密钥、测试数据库、生成素材或临时日志。
- 后端 Ruff 和测试通过。
- 前端单元测试和构建通过。
- 安全扫描无高危发现。
- 高风险路径经过维护者 review。

## 高风险变更

以下变更需要额外谨慎：

- 认证、Session、CSRF、Cookie。
- 管理员权限、会员额度、支付履约。
- Stripe webhook、对象存储、外部图片下载。
- AI prompt、智能体日志、用户内容保存。
- GitHub Actions、CI、依赖和发布流程。

这类变更应补充边界测试，并在 PR 中明确说明安全影响。
