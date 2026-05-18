<script setup lang="ts">
import { CircleCheck, Loading, MoreFilled } from '@element-plus/icons-vue'
import type { ArticleRunEvent } from '../types/articleRuns'

defineProps<{
  events: ArticleRunEvent[]
}>()

const fallbackSteps = [
  { name: '选题理解 Agent', state: 'done', detail: 'Brief 已生成' },
  { name: '标题 Agent', state: 'active', detail: '等待标题确认' },
  { name: '大纲 Agent', state: 'idle', detail: '等待恢复' },
  { name: '正文 Agent', state: 'idle', detail: '未开始' },
  { name: '配图规划 Agent', state: 'idle', detail: '未开始' },
]
</script>

<template>
  <section class="panel">
    <div class="section-heading">
      <span>智能体过程</span>
      <el-tag type="info" effect="plain">{{ events.length || 5 }} 条</el-tag>
    </div>

    <ol class="agent-list">
      <li v-for="step in fallbackSteps" :key="step.name" :class="`agent-${step.state}`">
        <span class="agent-icon">
          <el-icon v-if="step.state === 'done'"><CircleCheck /></el-icon>
          <el-icon v-else-if="step.state === 'active'" class="is-spinning"><Loading /></el-icon>
          <el-icon v-else><MoreFilled /></el-icon>
        </span>
        <span>
          <strong>{{ step.name }}</strong>
          <small>{{ step.detail }}</small>
        </span>
      </li>
    </ol>

    <div v-if="events.length" class="event-feed">
      <div v-for="event in events.slice(-5)" :key="event.id" class="event-line">
        <code>#{{ event.sequence }}</code>
        <span>{{ event.event }}</span>
      </div>
    </div>
  </section>
</template>
