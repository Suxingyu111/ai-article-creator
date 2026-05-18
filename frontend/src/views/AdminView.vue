<script setup lang="ts">
import AppShell from '../layouts/AppShell.vue'

const metrics = [
  { name: '任务总数', value: '128', trend: '+16%' },
  { name: '成功率', value: '94.2%', trend: '+2.1%' },
  { name: '平均耗时', value: '11m 42s', trend: '-8%' },
  { name: '预估成本', value: '$37.40', trend: '+5%' },
]

const agents = [
  { name: '标题 Agent', duration: '12.4s', success: '98%', cost: '$0.008' },
  { name: '大纲 Agent', duration: '18.7s', success: '96%', cost: '$0.012' },
  { name: '正文 Agent', duration: '248.2s', success: '92%', cost: '$0.21' },
  { name: '配图规划 Agent', duration: '31.6s', success: '94%', cost: '$0.04' },
]
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Admin</p>
        <h2>管理后台</h2>
      </div>
      <el-tag type="info" effect="plain">开发数据</el-tag>
    </div>

    <div class="metric-grid">
      <article v-for="metric in metrics" :key="metric.name" class="metric-card">
        <span>{{ metric.name }}</span>
        <strong>{{ metric.value }}</strong>
        <small>{{ metric.trend }}</small>
      </article>
    </div>

    <el-table :data="agents" class="data-table">
      <el-table-column prop="name" label="智能体" />
      <el-table-column prop="duration" label="平均耗时" />
      <el-table-column prop="success" label="成功率" />
      <el-table-column prop="cost" label="单次成本" />
    </el-table>
  </AppShell>
</template>
