<script setup lang="ts">
const quotas = [
  { label: '文章生成', used: 4, total: 30, tone: 'teal' },
  { label: 'AI 生图', used: 2, total: 20, tone: 'amber' },
  { label: '图库搜索', used: 18, total: 200, tone: 'blue' },
  { label: '高级导出', used: 1, total: 30, tone: 'rose' },
]
</script>

<template>
  <section class="panel quota-panel">
    <div class="section-heading">
      <span>会员额度</span>
      <el-tag effect="plain" type="success">Pro</el-tag>
    </div>

    <div v-for="quota in quotas" :key="quota.label" class="quota-row">
      <div class="quota-label">
        <span>{{ quota.label }}</span>
        <strong>{{ quota.total - quota.used }}</strong>
      </div>
      <el-progress
        :percentage="Math.round((quota.used / quota.total) * 100)"
        :show-text="false"
        :stroke-width="8"
        :class="`quota-${quota.tone}`"
      />
      <small>{{ quota.used }} / {{ quota.total }}</small>
    </div>
  </section>
</template>
