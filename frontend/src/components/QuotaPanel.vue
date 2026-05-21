<script setup lang="ts">
import { computed } from 'vue'

import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()

const quotaMeta = {
  article_generation: { label: '文章生成', tone: 'teal' },
  ai_image_generation: { label: 'AI 生图', tone: 'amber' },
  stock_search: { label: '图库搜索', tone: 'blue' },
  advanced_export: { label: '高级导出', tone: 'rose' },
}

const quotas = computed(() =>
  Object.entries(quotaMeta).map(([key, meta]) => {
    const membershipQuota = auth.membership?.quotas[key]
    const quota = auth.quotas[key]
    const unlimited = membershipQuota?.mode === 'unlimited'
    return {
      key,
      ...meta,
      unlimited,
      used: membershipQuota?.used_value ?? quota?.used_value ?? 0,
      total: membershipQuota?.limit_value ?? quota?.limit_value ?? 0,
      remaining: membershipQuota?.remaining_value ?? quota?.remaining_value ?? 0,
    }
  }),
)
</script>

<template>
  <section class="panel quota-panel">
    <div class="section-heading">
      <span>会员额度</span>
      <el-tag effect="plain" type="success">{{ auth.planLabel }}</el-tag>
    </div>

    <div v-for="quota in quotas" :key="quota.key" class="quota-row">
      <div class="quota-label">
        <span>{{ quota.label }}</span>
        <strong>{{ quota.unlimited ? '不限' : quota.remaining }}</strong>
      </div>
      <el-progress
        :percentage="quota.unlimited ? 100 : quota.total > 0 ? Math.round((quota.used / quota.total) * 100) : 0"
        :show-text="false"
        :stroke-width="8"
        :class="`quota-${quota.tone}`"
      />
      <small>{{ quota.unlimited ? `已使用 ${quota.used}` : `${quota.used} / ${quota.total}` }}</small>
    </div>
  </section>
</template>
