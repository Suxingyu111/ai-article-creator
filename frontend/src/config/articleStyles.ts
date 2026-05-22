import type { ArticleStylePreset } from '../types/articleRuns'

export interface ArticleStyleOption {
  value: ArticleStylePreset
  label: string
  description: string
}

export const articleStyleOptions: ArticleStyleOption[] = [
  {
    value: 'default',
    label: '默认智能风格',
    description: '自动平衡专业性、可读性和行动建议。',
  },
  {
    value: 'practical_guide',
    label: '实用方法型',
    description: '适合教程、工具、效率和运营方法。',
  },
  {
    value: 'deep_analysis',
    label: '深度分析型',
    description: '适合趋势判断、技术分析和商业拆解。',
  },
  {
    value: 'story_insight',
    label: '故事洞察型',
    description: '适合经验复盘、个人成长和共鸣表达。',
  },
  {
    value: 'opinion_column',
    label: '观点评论型',
    description: '适合热点评论、认知差和反常识观点。',
  },
  {
    value: 'case_review',
    label: '案例复盘型',
    description: '适合产品、项目、营销和创业案例复盘。',
  },
  {
    value: 'light_social',
    label: '轻松口语型',
    description: '适合轻阅读、社媒传播和泛知识内容。',
  },
]

export function articleStyleLabel(value?: string | null) {
  return articleStyleOptions.find((option) => option.value === value)?.label ?? '默认智能风格'
}
