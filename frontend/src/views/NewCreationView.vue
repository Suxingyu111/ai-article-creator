<script setup lang="ts">
import { computed, onMounted, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { MagicStick } from '@element-plus/icons-vue'

import { articleStyleOptions } from '../config/articleStyles'
import AppShell from '../layouts/AppShell.vue'
import QuotaPanel from '../components/QuotaPanel.vue'
import { useArticleRunsStore } from '../stores/articleRuns'
import { useAuthStore } from '../stores/auth'
import type { ArticleRunCreateRequest, VisualStrategy } from '../types/articleRuns'

const router = useRouter()
const store = useArticleRunsStore()
const auth = useAuthStore()

const form = reactive<ArticleRunCreateRequest>({
  topic: 'AI 如何改变个人知识管理',
  audience: '中文自媒体读者',
  tone: '专业但易懂',
  article_style: 'default',
  target_platform: 'wechat_longform',
  expected_length: 3000,
  visual_preference: ['pexels', 'mermaid', 'iconify', 'svg'],
  hitl_mode: 'auto',
  asset_plan_review: false,
})

const visualOptions: Array<{ label: string; value: VisualStrategy }> = [
  { label: 'Pexels 图库', value: 'pexels' },
  { label: 'Unsplash 图库', value: 'unsplash' },
  { label: 'Pixabay 图库', value: 'pixabay' },
  { label: 'Openverse 开放素材', value: 'openverse' },
  { label: 'Nano Banana 生图', value: 'nano_banana' },
  { label: 'OpenAI Images', value: 'openai_image' },
  { label: 'Mermaid 图表', value: 'mermaid' },
  { label: 'Iconify 图标', value: 'iconify' },
  { label: '本地表情包模板', value: 'local_meme_template' },
  { label: 'Imgflip 模板', value: 'imgflip' },
  { label: 'GIPHY 动图', value: 'giphy' },
  { label: '表情包搜索', value: 'bing_meme' },
  { label: 'SVG 概念图', value: 'svg' },
]

const allowedProviders = computed(() => new Set(auth.membership?.allowed_providers ?? []))

const resolvedVisualOptions = computed(() =>
  visualOptions.map((option) => ({
    ...option,
    disabled: allowedProviders.value.size > 0 && !allowedProviders.value.has(option.value),
  })),
)

onMounted(async () => {
  await auth.refreshMembership()
  if (allowedProviders.value.size > 0) {
    const filtered = (form.visual_preference ?? []).filter((provider) =>
      allowedProviders.value.has(provider),
    )
    form.visual_preference = filtered.length ? filtered : ['svg']
  }
})

async function submit() {
  try {
    const created = await store.create(form)
    ElMessage.success('创作任务已创建。')
    await router.push(`/workspace/${created.run_id}`)
  } catch {
    ElMessage.error(store.error ?? '创作任务创建失败。')
  }
}
</script>

<template>
  <AppShell>
    <div class="workspace-grid two-column">
      <section class="panel form-panel">
        <div class="page-header compact">
          <div>
            <p class="eyebrow">New Run</p>
            <h2>新建图文创作</h2>
          </div>
          <el-tag effect="plain">{{ form.hitl_mode === 'auto' ? '自动闭环' : '人工确认' }}</el-tag>
        </div>

        <el-form label-position="top" @submit.prevent="submit">
          <el-form-item label="选题">
            <el-input v-model="form.topic" maxlength="200" show-word-limit />
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="目标读者">
              <el-input v-model="form.audience" />
            </el-form-item>
            <el-form-item label="自定义语气补充">
              <el-input v-model="form.tone" />
            </el-form-item>
          </div>
          <el-form-item label="文章风格">
            <el-radio-group v-model="form.article_style" class="style-option-grid">
              <el-radio
                v-for="option in articleStyleOptions"
                :key="option.value"
                :value="option.value"
                class="style-option"
                border
              >
                <strong>{{ option.label }}</strong>
                <small>{{ option.description }}</small>
              </el-radio>
            </el-radio-group>
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="发布平台">
              <el-select v-model="form.target_platform">
                <el-option label="公众号长文" value="wechat_longform" />
                <el-option label="博客文章" value="blog" />
                <el-option label="LinkedIn" value="linkedin" />
              </el-select>
            </el-form-item>
            <el-form-item label="期望字数">
              <el-input-number v-model="form.expected_length" :min="500" :max="10000" :step="500" />
            </el-form-item>
          </div>
          <el-form-item label="配图偏好">
            <el-checkbox-group v-model="form.visual_preference">
              <el-checkbox-button
                v-for="option in resolvedVisualOptions"
                :key="option.value"
                :value="option.value"
                :disabled="option.disabled"
              >
                {{ option.label }}{{ option.disabled ? ' · VIP' : '' }}
              </el-checkbox-button>
            </el-checkbox-group>
            <small v-if="auth.membership?.tier === 'free'" class="field-hint">
              免费用户仅开放低成本图片来源，升级 VIP 可使用全部来源。
            </small>
          </el-form-item>
          <el-form-item label="确认模式">
            <el-radio-group v-model="form.hitl_mode">
              <el-radio-button value="auto">自动生成完整文章</el-radio-button>
              <el-radio-button value="required">标题和大纲需确认</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="配图方案">
            <el-switch
              v-model="form.asset_plan_review"
              active-text="生成方案后人工审阅"
              inactive-text="自动生成配图"
            />
          </el-form-item>
          <el-button type="primary" :icon="MagicStick" :loading="store.isCreating" @click="submit">
            创建任务
          </el-button>
        </el-form>
      </section>

      <QuotaPanel />
    </div>
  </AppShell>
</template>
