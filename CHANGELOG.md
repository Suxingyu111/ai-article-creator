# 更新日志

本项目遵循 Keep a Changelog 的组织方式，并使用语义化版本作为长期目标。当前仍处于开源准备阶段。

## Unreleased

### Added

- 新增开源就绪与安全治理方案。
- 新增 Apache-2.0 许可证、安全策略、贡献指南、行为准则和发布记录。
- 新增 GitHub Actions CI、secret scanning、CodeQL、Dependency Review、OpenSSF Scorecard 和 SBOM 工作流。
- 新增 Dependabot 和 gitleaks 配置。

### Changed

- 收紧管理员额度绕过和智能体 prompt/payload 日志的默认配置。
- 登录和注册表单默认不再预填测试账号、测试密码和示例昵称。

### Security

- 建立开源前 secret scan、依赖审计、代码扫描和发布前验收基线。
