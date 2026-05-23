<script setup lang="ts">
import { computed, ref } from 'vue'
import { Icon } from '@iconify/vue'

const props = defineProps<{
  assets?: unknown[]
  pendingAssetId?: string | null
}>()

const emit = defineEmits<{
  revise: [payload: { assetId: string; action: 'replace_search' | 'regenerate' | 'detach' }]
}>()

const strategies = [
  { provider: 'pexels', name: 'Pexels', icon: 'lucide:image', state: '图库候选' },
  { provider: 'unsplash', name: 'Unsplash', icon: 'lucide:camera', state: '照片' },
  { provider: 'pixabay', name: 'Pixabay', icon: 'lucide:images', state: '图库' },
  { provider: 'openverse', name: 'Openverse', icon: 'lucide:badge-check', state: '开放授权' },
  { provider: 'nano_banana', name: 'Nano Banana', icon: 'lucide:sparkles', state: '生图' },
  { provider: 'openai_image', name: 'OpenAI Images', icon: 'lucide:wand-sparkles', state: '原创' },
  { provider: 'mermaid', name: 'Mermaid', icon: 'lucide:git-branch', state: '流程图' },
  { provider: 'iconify', name: 'Iconify', icon: 'lucide:shapes', state: '图标' },
  { provider: 'local_meme_template', name: '本地表情包模板', icon: 'lucide:message-square-text', state: '模板' },
  { provider: 'imgflip', name: 'Imgflip', icon: 'lucide:captions', state: '模板' },
  { provider: 'giphy', name: 'GIPHY', icon: 'lucide:badge-play', state: '动图' },
  { provider: 'bing_meme', name: '表情包搜索', icon: 'lucide:smile-plus', state: '多源' },
  { provider: 'svg', name: 'SVG 概念图', icon: 'lucide:panel-top', state: '概念图' },
  { provider: 'skip_slot', name: '已跳过', icon: 'lucide:circle-slash', state: '低相关' },
]

const selectedProvider = ref<string | null>(null)
const assetItems = computed(() => (props.assets ?? []) as Array<Record<string, unknown>>)
const providerCounts = computed(() => {
  const counts = new Map<string, number>()
  for (const asset of assetItems.value) {
    const provider = assetProvider(asset)
    counts.set(provider, (counts.get(provider) ?? 0) + 1)
  }
  return counts
})
const strategyItems = computed(() =>
  strategies.map((strategy) => {
    const count = providerCounts.value.get(strategy.provider) ?? 0
    return {
      ...strategy,
      count,
      displayState: count > 0 ? `本篇 ${count}` : '本篇未使用',
    }
  }),
)
const selectedStrategy = computed(() =>
  strategies.find((strategy) => strategy.provider === selectedProvider.value),
)
const selectedProviderCount = computed(() =>
  selectedProvider.value ? (providerCounts.value.get(selectedProvider.value) ?? 0) : assetItems.value.length,
)
const selectedProviderLabel = computed(() =>
  selectedProvider.value ? providerLabel(selectedProvider.value) : '',
)
const filteredAssetItems = computed(() => {
  if (!selectedProvider.value) return assetItems.value
  return assetItems.value.filter((asset) => assetProvider(asset) === selectedProvider.value)
})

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
  skip_slot: '已跳过低相关图片',
}

const assetTypeLabels: Record<string, string> = {
  image: '图片',
  diagram: '流程图',
  icon: '图标卡片',
  svg: '概念图',
  skipped: '已跳过',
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
  const provider = assetProvider(asset)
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

function assetVision(asset: Record<string, unknown>) {
  const quality = nestedRecord(assetMetadata(asset), 'quality_gate')
  const vision = nestedRecord(quality, 'vision')
  if (typeof vision.score !== 'number') return ''
  const reasons = Array.isArray(vision.reasons) ? vision.reasons.map(String).join('、') : ''
  return reasons ? `Vision ${vision.score}：${reasons}` : `Vision ${vision.score}`
}

function assetSkipStatus(asset: Record<string, unknown>) {
  const metadata = assetMetadata(asset)
  if (assetProvider(asset) !== 'skip_slot' && metadata.action !== 'skip_slot') return ''
  const message =
    typeof metadata.user_visible_message === 'string'
      ? metadata.user_visible_message
      : '该段落没有找到足够相关的图片，已跳过以避免错图。'
  return `已跳过低相关图片：${message}`
}

function assetAttemptedProviders(asset: Record<string, unknown>) {
  const strategy = nestedRecord(assetMetadata(asset), 'strategy')
  const attempted = strategy.attempted_providers
  if (Array.isArray(attempted) && attempted.length) {
    return `尝试来源：${attempted.map((item) => String(item)).join(' → ')}`
  }
  return ''
}

function assetVisionRisk(asset: Record<string, unknown>) {
  const quality = nestedRecord(assetMetadata(asset), 'quality_gate')
  const vision = nestedRecord(quality, 'vision')
  if (typeof vision.generic_stock_risk === 'string') {
    return `泛图库风险：${vision.generic_stock_risk}`
  }
  return ''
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

function assetProvider(asset: Record<string, unknown>) {
  const providerMeta = nestedRecord(assetMetadata(asset), 'provider')
  if (typeof asset.provider === 'string') return asset.provider
  if (typeof providerMeta.provider === 'string') return providerMeta.provider
  return 'asset'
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
  if (!id || props.pendingAssetId) return
  emit('revise', { assetId: id, action })
}

function isAssetPending(asset: Record<string, unknown>) {
  const id = assetId(asset)
  return Boolean(id && props.pendingAssetId === id)
}

function selectProvider(provider: string) {
  selectedProvider.value = selectedProvider.value === provider ? null : provider
}

function clearProviderFilter() {
  selectedProvider.value = null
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
      <el-tag effect="plain">
        {{ selectedProvider ? `${selectedStrategy?.name ?? '已筛选'} ${selectedProviderCount}` : `${strategies.length} 类` }}
      </el-tag>
    </div>

    <div class="asset-filter-summary">
      <button
        type="button"
        class="asset-filter-all"
        :class="{ 'is-active': !selectedProvider }"
        data-test="asset-filter-all"
        @click="clearProviderFilter"
      >
        全部素材
        <small>{{ assetItems.length }}</small>
      </button>
      <span v-if="selectedProvider">
        当前筛选：{{ selectedStrategy?.name ?? selectedProvider }}，
        {{ selectedProviderCount ? `共 ${selectedProviderCount} 张` : '本篇暂未使用' }}
      </span>
      <span v-else>点击来源卡片可筛选下方素材，查看每张图来自哪个 provider。</span>
    </div>

    <div class="asset-grid">
      <button
        v-for="strategy in strategyItems"
        :key="strategy.provider"
        class="asset-option"
        :class="{
          'is-active': selectedProvider === strategy.provider,
          'is-unused': strategy.count === 0,
        }"
        type="button"
        :aria-pressed="selectedProvider === strategy.provider"
        :data-test="`asset-provider-${strategy.provider}`"
        @click="selectProvider(strategy.provider)"
      >
        <Icon :icon="strategy.icon" />
        <span>{{ strategy.name }}</span>
        <small>{{ strategy.displayState }}</small>
        <small class="asset-option-kind">{{ strategy.state }}</small>
      </button>
    </div>

    <div v-if="filteredAssetItems.length" class="asset-result-list">
      <div
        v-for="asset in filteredAssetItems"
        :key="String(asset.asset_id ?? asset.id)"
        class="asset-result"
        :class="{ 'has-preview': assetImageUrl(asset) }"
        :aria-busy="isAssetPending(asset)"
        data-test="asset-result"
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
          <small v-if="assetVision(asset)" class="asset-match">{{ assetVision(asset) }}</small>
          <small v-if="assetSkipStatus(asset)" class="asset-match asset-skip">{{ assetSkipStatus(asset) }}</small>
          <small v-if="assetAttemptedProviders(asset)" class="asset-fallback">{{ assetAttemptedProviders(asset) }}</small>
          <small v-if="assetVisionRisk(asset)" class="asset-match">{{ assetVisionRisk(asset) }}</small>
          <small v-if="assetFallback(asset)" class="asset-fallback">{{ assetFallback(asset) }}</small>
          <p v-if="assetReason(asset)" class="asset-reason">{{ assetReason(asset) }}</p>
          <div class="asset-actions">
            <button
              type="button"
              data-test="asset-replace-search"
              :disabled="isAssetPending(asset)"
              @click="emitRevision(asset, 'replace_search')"
            >
              换一张
            </button>
            <button
              type="button"
              data-test="asset-regenerate"
              :disabled="isAssetPending(asset)"
              @click="emitRevision(asset, 'regenerate')"
            >
              重新生成
            </button>
            <button
              type="button"
              data-test="asset-detach"
              :disabled="isAssetPending(asset)"
              @click="emitRevision(asset, 'detach')"
            >
              移除
            </button>
          </div>
        </div>
      </div>
    </div>
    <p v-else-if="selectedProvider" class="asset-empty-state">
      本篇暂未使用 {{ selectedProviderLabel }}。可以在新建创作的配图偏好或配图方案审阅中选择该来源。
    </p>
    <p v-else class="asset-empty-state">暂无生成素材，文章完成后会在这里展示配图来源和匹配证据。</p>
  </section>
</template>
