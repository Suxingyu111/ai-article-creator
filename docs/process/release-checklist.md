# 发布检查清单

## 发布前

- [ ] 确认目标分支已完成 Human QA。
- [ ] 确认 `CHANGELOG.md` 已更新。
- [ ] 确认数据库迁移可重复执行，并有回滚或兼容策略。
- [ ] 确认 API 文档、状态文档和 README 与当前行为一致。
- [ ] 确认没有提交 `.env`、真实密钥、本地数据库、生成素材或临时日志。
- [ ] 确认后端 Ruff 和测试通过。
- [ ] 确认前端单元测试和构建通过。
- [ ] 确认 `npm audit --prefix frontend --audit-level=moderate` 通过。
- [ ] 确认 `gitleaks detect --redact --source .` 通过。
- [ ] 确认 GitHub secret scanning、push protection、Dependabot alerts 已开启。
- [ ] 确认生产密钥只存在于部署平台 secret store 或 GitHub Secrets。
- [ ] 确认 Stripe webhook、Cookie、CORS、对象存储和 CDN 配置正确。

## 发布后

- [ ] 检查 GitHub Actions、CodeQL、Dependency Review、Scorecard 和 SBOM 工作流结果。
- [ ] 检查应用健康接口。
- [ ] 检查登录、创建文章、素材生成、会员状态和支付回调关键路径。
- [ ] 检查错误日志和第三方服务告警。
- [ ] 如发现泄露密钥，立即撤销并按 `SECURITY.md` 处置。
