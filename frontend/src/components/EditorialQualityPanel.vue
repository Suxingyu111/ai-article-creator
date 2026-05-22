<script setup lang="ts">
import { computed } from 'vue'
import type { ArticleRunEvent } from '../types/articleRuns'

const props = defineProps<{
  events: ArticleRunEvent[]
}>()

const finalEvent = computed(() => latest('editorial.final.checked'))
const titleEvent = computed(() => latest('editorial.title.checked'))
const outlineEvent = computed(() => latest('editorial.outline.checked'))
const bodyEvent = computed(() => latest('editorial.body.section.checked'))
const claimsEvent = computed(() => latest('editorial.claims.checked'))
const visualEvent = computed(() => latest('editorial.visual.plan.checked'))
const visionEvent = computed(() => latest('asset.vision.checked'))
const briefEvent = computed(() => latest('editorial.brief.created'))

const finalLabel = computed(() => {
  const score = numeric(finalEvent.value?.data.score)
  return score === null ? '待评分' : `最终 ${score}`
})
const briefPainPoint = computed(() => {
  const values = briefEvent.value?.data.reader_pain_points
  if (Array.isArray(values) && values.length > 0) return String(values[0])
  return '等待编辑总纲'
})
const unresolvedClaims = computed(() => numeric(claimsEvent.value?.data.unresolved_high_risk_count) ?? 0)

const cards = computed(() => [
  {
    label: '标题',
    value: scoreText(titleEvent.value),
    state: passedState(titleEvent.value),
  },
  {
    label: '大纲',
    value: scoreText(outlineEvent.value),
    state: passedState(outlineEvent.value),
  },
  {
    label: '正文',
    value: scoreText(bodyEvent.value),
    state: passedState(bodyEvent.value),
  },
  {
    label: '事实',
    value: claimsText(claimsEvent.value),
    state: unresolvedClaims.value > 0 ? 'risk' : claimsEvent.value ? 'ok' : 'idle',
  },
  {
    label: '配图',
    value: scoreText(visualEvent.value),
    state: passedState(visualEvent.value),
  },
  {
    label: 'Vision',
    value: scoreText(visionEvent.value),
    state: passedState(visionEvent.value),
  },
])

const issueCodes = computed(() => {
  const data = finalEvent.value?.data ?? bodyEvent.value?.data ?? {}
  const issues = data.issue_codes
  return Array.isArray(issues) ? issues.map(String).slice(0, 4) : []
})

function latest(eventName: string) {
  return [...props.events].reverse().find((event) => event.event === eventName)
}

function scoreText(event?: ArticleRunEvent) {
  const score = numeric(event?.data.score)
  return score === null ? '待检查' : `${score}`
}

function claimsText(event?: ArticleRunEvent) {
  const total = numeric(event?.data.high_risk_count)
  if (total === null) return '待检查'
  return `${total} 项`
}

function passedState(event?: ArticleRunEvent) {
  if (!event) return 'idle'
  return event.data.passed === false ? 'risk' : 'ok'
}

function numeric(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}
</script>

<template>
  <section class="panel editorial-quality-panel">
    <div class="section-heading">
      <span>内容质量</span>
      <span class="quality-final" :class="{ 'is-risk': finalEvent?.data.passed === false }">
        {{ finalLabel }}
      </span>
    </div>

    <p class="quality-brief">{{ briefPainPoint }}</p>

    <div class="quality-card-grid">
      <div v-for="card in cards" :key="card.label" class="quality-card" :class="`is-${card.state}`">
        <small>{{ card.label }}</small>
        <strong>{{ card.label }} {{ card.value }}</strong>
      </div>
    </div>

    <div v-if="issueCodes.length" class="quality-issues">
      <span v-for="issue in issueCodes" :key="issue">{{ issue }}</span>
    </div>
    <p v-else class="quality-note">质量门会同步检查标题、大纲、正文、事实、配图和视觉匹配。</p>
  </section>
</template>
