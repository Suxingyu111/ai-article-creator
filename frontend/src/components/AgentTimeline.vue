<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheck, CircleClose, Loading, MoreFilled } from '@element-plus/icons-vue'
import type { ArticleRunEvent } from '../types/articleRuns'

const props = defineProps<{
  events: ArticleRunEvent[]
}>()

const agentLabels: Record<string, string> = {
  title_agent: '标题生成 Agent',
  outline_agent: '大纲生成 Agent',
  body_agent: '正文创作 Agent',
  asset_analysis_agent: '配图分析 Agent',
  asset_generation_agent: '配图生成 Agent',
}

const steps = computed(() =>
  Object.entries(agentLabels).map(([agentName, label]) => {
    const started = props.events.some(
      (event) => event.event === 'agent.started' && event.data.agent_name === agentName,
    )
    const completed = props.events.some(
      (event) => event.event === 'agent.completed' && event.data.agent_name === agentName,
    )
    const failedEvent = props.events.find(
      (event) => event.event === 'agent.failed' && event.data.agent_name === agentName,
    )
    const completedEvent = props.events.find(
      (event) => event.event === 'agent.completed' && event.data.agent_name === agentName,
    )
    const duration = formatDuration(
      Number(completedEvent?.data.duration_ms ?? failedEvent?.data.duration_ms ?? 0),
    )
    const error = typeof failedEvent?.data.error_message === 'string' ? failedEvent.data.error_message : ''
    return {
      name: label,
      state: failedEvent ? 'failed' : completed ? 'done' : started ? 'active' : 'idle',
      detail: failedEvent
        ? `失败${duration ? ` / ${duration}` : ''}${error ? ` / ${error}` : ''}`
        : completed
          ? `已完成${duration ? ` / ${duration}` : ''}`
          : started
            ? '执行中'
            : '等待执行',
    }
  }),
)

function formatDuration(durationMs: number) {
  if (!Number.isFinite(durationMs) || durationMs <= 0) return ''
  if (durationMs < 1000) return `${durationMs}ms`
  return `${(durationMs / 1000).toFixed(1)}s`
}
</script>

<template>
  <section class="panel">
    <div class="section-heading">
      <span>智能体过程</span>
      <el-tag type="info" effect="plain">{{ events.length || 5 }} 条</el-tag>
    </div>

    <ol class="agent-list">
      <li v-for="step in steps" :key="step.name" :class="`agent-${step.state}`">
        <span class="agent-icon">
          <el-icon v-if="step.state === 'done'"><CircleCheck /></el-icon>
          <el-icon v-else-if="step.state === 'failed'"><CircleClose /></el-icon>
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
