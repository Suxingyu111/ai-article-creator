<script setup lang="ts">
import { computed } from 'vue'
import { Icon } from '@iconify/vue'

const props = defineProps<{
  assets?: unknown[]
}>()

const emit = defineEmits<{
  revise: [payload: { assetId: string; action: 'replace_search' | 'regenerate' | 'detach' }]
}>()

const strategies = [
  { name: 'Pexels', icon: 'lucide:image', state: '候选 12' },
  { name: 'Unsplash', icon: 'lucide:camera', state: '照片' },
  { name: 'Pixabay', icon: 'lucide:images', state: '图库' },
  { name: 'Openverse', icon: 'lucide:badge-check', state: '开放授权' },
  { name: 'Nano Banana', icon: 'lucide:sparkles', state: '生图' },
  { name: 'OpenAI Images', icon: 'lucide:wand-sparkles', state: '原创' },
  { name: 'Mermaid', icon: 'lucide:git-branch', state: '流程图 2' },
  { name: 'Iconify', icon: 'lucide:shapes', state: '图标 8' },
  { name: '本地表情包模板', icon: 'lucide:message-square-text', state: '模板' },
  { name: 'Imgflip', icon: 'lucide:captions', state: '模板' },
  { name: 'GIPHY', icon: 'lucide:badge-play', state: '动图' },
  { name: '表情包搜索', icon: 'lucide:smile-plus', state: '多源' },
  { name: 'SVG 概念图', icon: 'lucide:panel-top', state: '模板 3' },
]

const assetItems = computed(() => (props.assets ?? []) as Array<Record<string, unknown>>)

const providerLabels: Record<string, string> = {
  pexels: 'Pexels 图库',
  unsplash: 'Unsplash 图库',
  pixabay: 'Pixabay 图库',
  openverse: 'Openverse 开放素材',
  nano_banana: 'Nano Banana 生图',
  openai_image: 'OpenAI Images',
  mermaid: 'Mermaid 图表',
  iconify: 'Iconify 图标',
  local_meme_template: '本地表情包模板',
  imgflip: 'Imgflip 模板',
  bing_meme: '表情包搜索',
  giphy: 'GIPHY 动图',
  svg: 'SVG 概念图',
}

const assetTypeLabels: Record<string, string> = {
  image: '图片',
  diagram: '流程图',
  icon: '图标卡片',
  svg: '概念图',
}

function assetLabel(asset: Record<string, unknown>) {
  if (typeof asset.caption === 'string') return asset.caption
  if (typeof asset.title === 'string') return asset.title
  if (typeof asset.provider === 'string') return `${asset.provider} 素材`
  return '生成素材'
}

function assetMeta(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const providerMeta = nestedRecord(metadata, 'provider')
  const storageMeta = nestedRecord(metadata, 'storage')
  const provider =
    typeof asset.provider === 'string'
      ? asset.provider
      : typeof providerMeta.provider === 'string'
        ? providerMeta.provider
        : 'asset'
  const assetType =
    typeof asset.asset_type === 'string'
      ? asset.asset_type
      : typeof providerMeta.asset_type === 'string'
        ? providerMeta.asset_type
        : 'asset'
  const storageBackend =
    typeof asset.storage_backend === 'string'
      ? asset.storage_backend
      : typeof storageMeta.backend === 'string'
        ? storageMeta.backend
        : typeof asset.storage_url === 'string'
          ? '已落库'
          : '已规划'
  return `${providerLabel(provider)} / ${assetTypeLabel(assetType)} / ${storageBackend}`
}

function assetMetadata(asset: Record<string, unknown>) {
  return isRecord(asset.metadata) ? asset.metadata : {}
}

function assetPlacement(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const slot = nestedRecord(metadata, 'slot')
  const sectionId =
    typeof asset.section_id === 'string'
      ? asset.section_id
      : typeof slot.section_id === 'string'
        ? slot.section_id
      : typeof metadata.section_id === 'string'
        ? metadata.section_id
        : '未定位章节'
  const paragraphIndex =
    typeof asset.paragraph_index === 'number'
      ? asset.paragraph_index
      : typeof slot.paragraph_index === 'number'
        ? slot.paragraph_index
      : typeof metadata.paragraph_index === 'number'
        ? metadata.paragraph_index
        : null
  return paragraphIndex ? `${sectionId} · 第 ${paragraphIndex} 段` : sectionId
}

function assetMatch(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const candidate = nestedRecord(metadata, 'candidate')
  const score =
    typeof asset.match_score === 'number'
      ? asset.match_score
      : typeof candidate.match_score === 'number'
        ? candidate.match_score
      : typeof metadata.match_score === 'number'
        ? metadata.match_score
        : null
  return score ? `匹配 ${score}` : '待评分'
}

function assetReason(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const candidate = nestedRecord(metadata, 'candidate')
  const strategy = nestedRecord(metadata, 'strategy')
  if (typeof asset.selected_reason === 'string') return asset.selected_reason
  if (typeof candidate.selected_reason === 'string') return candidate.selected_reason
  if (typeof metadata.selected_reason === 'string') return metadata.selected_reason
  if (typeof strategy.decision_reason === 'string') return strategy.decision_reason
  if (typeof metadata.paragraph_excerpt === 'string') return metadata.paragraph_excerpt
  if (typeof metadata.visual_intent === 'string') return metadata.visual_intent
  return ''
}

function assetSource(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  const provider = nestedRecord(metadata, 'provider')
  const sourceUrl =
    typeof asset.source_url === 'string'
      ? asset.source_url
      : typeof provider.source_url === 'string'
        ? provider.source_url
        : null
  if (sourceUrl) return `来源：${sourceHost(sourceUrl)}`
  if (typeof provider.license_title === 'string') return `授权：${provider.license_title}`
  const attribution = nestedRecord(metadata, 'attribution')
  if (typeof attribution.author_name === 'string') return `署名：${attribution.author_name}`
  if (typeof attribution.license_title === 'string') return `授权：${attribution.license_title}`
  return '来源：系统生成'
}

function assetAttribution(asset: Record<string, unknown>) {
  const attribution = nestedRecord(assetMetadata(asset), 'attribution')
  if (typeof attribution.author_name === 'string') return `署名：${attribution.author_name}`
  if (typeof attribution.license_title === 'string') return `授权：${attribution.license_title}`
  return ''
}

function assetQuality(asset: Record<string, unknown>) {
  const quality = nestedRecord(assetMetadata(asset), 'quality_gate')
  if (typeof quality.score !== 'number') return ''
  const reasons = Array.isArray(quality.reasons) ? quality.reasons.map(String).join('、') : ''
  return reasons ? `质量门 ${quality.score}：${reasons}` : `质量门 ${quality.score}`
}

function assetFallback(asset: Record<string, unknown>) {
  const strategy = nestedRecord(assetMetadata(asset), 'strategy')
  const chain = strategy.fallback_chain
  if (!Array.isArray(chain) || chain.length === 0) return ''
  return `降级链：${chain.map((item) => String(item)).join(' → ')}`
}

function assetImageUrl(asset: Record<string, unknown>) {
  const storageUrl = asset.storage_url
  if (typeof storageUrl !== 'string') return null
  if (storageUrl.startsWith('/generated-assets/')) return storageUrl
  if (storageUrl.startsWith('https://')) return storageUrl
  return null
}

function assetId(asset: Record<string, unknown>) {
  const value = asset.asset_id ?? asset.id
  return typeof value === 'string' ? value : ''
}

function emitRevision(
  asset: Record<string, unknown>,
  action: 'replace_search' | 'regenerate' | 'detach',
) {
  const id = assetId(asset)
  if (!id) return
  emit('revise', { assetId: id, action })
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function nestedRecord(record: Record<string, unknown>, key: string) {
  const value = record[key]
  return isRecord(value) ? value : {}
}

function providerLabel(provider: string) {
  return providerLabels[provider] ?? provider
}

function assetTypeLabel(assetType: string) {
  return assetTypeLabels[assetType] ?? assetType
}

function sourceHost(value: string) {
  try {
    return new URL(value).hostname
  } catch {
    return value
  }
}
</script>

<template>
  <section class="panel asset-panel">
    <div class="section-heading">
      <span>配图策略</span>
      <el-tag effect="plain">13 类</el-tag>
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
          <small class="asset-source">{{ assetSource(asset) }}</small>
          <small v-if="assetAttribution(asset)" class="asset-source">{{ assetAttribution(asset) }}</small>
          <small v-if="assetQuality(asset)" class="asset-match">{{ assetQuality(asset) }}</small>
          <small v-if="assetFallback(asset)" class="asset-fallback">{{ assetFallback(asset) }}</small>
          <p v-if="assetReason(asset)" class="asset-reason">{{ assetReason(asset) }}</p>
          <div class="asset-actions">
            <button
              type="button"
              data-test="asset-replace-search"
              @click="emitRevision(asset, 'replace_search')"
            >
              换一张
            </button>
            <button
              type="button"
              data-test="asset-regenerate"
              @click="emitRevision(asset, 'regenerate')"
            >
              重新生成
            </button>
            <button type="button" data-test="asset-detach" @click="emitRevision(asset, 'detach')">
              移除
            </button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
