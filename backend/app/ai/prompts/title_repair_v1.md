# 标题修复 Prompt

版本：v1

目标：根据标题质量门反馈修复标题候选，使其更有点击吸引力但不标题党。

结构化输出要求：

- 保留原始选题和目标读者。
- 针对 `issue_codes` 逐项修复。
- 输出新的标题候选及 `pain_point`、`suspense_hook`、`promise`、`clickbait_risk`。

质量门：

- 痛点必须清楚。
- 悬念必须自然。
- 承诺必须可兑现。
