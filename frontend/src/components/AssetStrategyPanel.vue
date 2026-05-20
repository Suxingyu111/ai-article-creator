<script setup lang="ts">
import { computed } from 'vue'
import { Icon } from '@iconify/vue'

const props = defineProps<{
  assets?: unknown[]
}>()

const strategies = [
  { name: 'Pexels', icon: 'lucide:image', state: '候选 12' },
  { name: 'Mermaid', icon: 'lucide:git-branch', state: '流程图 2' },
  { name: 'Iconify', icon: 'lucide:shapes', state: '图标 8' },
  { name: 'SVG 概念图', icon: 'lucide:panel-top', state: '模板 3' },
  { name: 'Nano Banana', icon: 'lucide:sparkles', state: 'Pro' },
]

const assetItems = computed(() => (props.assets ?? []) as Array<Record<string, unknown>>)

function assetLabel(asset: Record<string, unknown>) {
  if (typeof asset.caption === 'string') return asset.caption
  if (typeof asset.title === 'string') return asset.title
  if (typeof asset.provider === 'string') return `${asset.provider} 素材`
  return '生成素材'
}

function assetMeta(asset: Record<string, unknown>) {
  const provider = typeof asset.provider === 'string' ? asset.provider : 'asset'
  const status = typeof asset.storage_url === 'string' ? '已落库' : '已规划'
  return `${provider} / ${status}`
}

function assetMetadata(asset: Record<string, unknown>) {
  return isRecord(asset.metadata) ? asset.metadata : {}
}

function assetPlacement(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const sectionId =
    typeof asset.section_id === 'string'
      ? asset.section_id
      : typeof metadata.section_id === 'string'
        ? metadata.section_id
        : '未定位章节'
  const paragraphIndex =
    typeof asset.paragraph_index === 'number'
      ? asset.paragraph_index
      : typeof metadata.paragraph_index === 'number'
        ? metadata.paragraph_index
        : null
  return paragraphIndex ? `${sectionId} · 第 ${paragraphIndex} 段` : sectionId
}

function assetMatch(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const score =
    typeof asset.match_score === 'number'
      ? asset.match_score
      : typeof metadata.match_score === 'number'
        ? metadata.match_score
        : null
  return score ? `匹配 ${score}` : '待评分'
}

function assetReason(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  if (typeof asset.selected_reason === 'string') return asset.selected_reason
  if (typeof metadata.selected_reason === 'string') return metadata.selected_reason
  if (typeof metadata.paragraph_excerpt === 'string') return metadata.paragraph_excerpt
  if (typeof metadata.visual_intent === 'string') return metadata.visual_intent
  return ''
}

function assetImageUrl(asset: Record<string, unknown>) {
  const storageUrl = asset.storage_url
  if (typeof storageUrl !== 'string') return null
  if (storageUrl.startsWith('/generated-assets/')) return storageUrl
  if (storageUrl.startsWith('https://images.pexels.com/')) return storageUrl
  return null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}
</script>

<template>
  <section class="panel asset-panel">
    <div class="section-heading">
      <span>配图策略</span>
      <el-tag effect="plain">5 类</el-tag>
    </div>

    <div class="asset-grid">
      <button v-for="strategy in strategies" :key="strategy.name" class="asset-option" type="button">
        <Icon :icon="strategy.icon" />
        <span>{{ strategy.name }}</span>
        <small>{{ strategy.state }}</small>
      </button>
    </div>

    <div v-if="assetItems.length" class="asset-result-list">
      <div
        v-for="asset in assetItems"
        :key="String(asset.asset_id ?? asset.id)"
        class="asset-result"
        :class="{ 'has-preview': assetImageUrl(asset) }"
      >
        <img v-if="assetImageUrl(asset)" :src="assetImageUrl(asset) ?? ''" :alt="assetLabel(asset)" />
        <div>
          <strong>{{ assetLabel(asset) }}</strong>
          <small>{{ assetMeta(asset) }}</small>
          <small class="asset-placement">{{ assetPlacement(asset) }}</small>
          <small class="asset-match">{{ assetMatch(asset) }}</small>
          <p v-if="assetReason(asset)" class="asset-reason">{{ assetReason(asset) }}</p>
        </div>
      </div>
    </div>
  </section>
</template>
