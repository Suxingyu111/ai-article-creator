<script setup lang="ts">
import { CreditCard, Star } from '@element-plus/icons-vue'
import QuotaPanel from '../components/QuotaPanel.vue'
import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()

const plans = [
  { name: 'Free', price: '$0', highlight: false, features: ['基础文章额度', 'Mermaid', 'Iconify'] },
  { name: 'Pro', price: '$19', highlight: true, features: ['更多图库搜索', 'SVG 概念图', '少量 AI 生图'] },
  { name: 'Premium', price: '$49', highlight: false, features: ['高额度', '优先队列', '高级配图策略'] },
]
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Billing</p>
        <h2>会员中心</h2>
      </div>
      <el-button type="primary" :icon="CreditCard">打开账单门户</el-button>
    </div>

    <section class="panel current-plan">
      <span>当前计划</span>
      <strong>{{ auth.subscription?.plan ?? 'free' }}</strong>
      <small>{{ auth.subscription?.status ?? 'active' }}</small>
    </section>

    <div class="workspace-grid two-column">
      <section class="plan-grid">
        <article v-for="plan in plans" :key="plan.name" class="plan-card" :class="{ featured: plan.highlight }">
          <div class="section-heading">
            <span>{{ plan.name }}</span>
            <el-icon v-if="plan.highlight"><Star /></el-icon>
          </div>
          <strong>{{ plan.price }}<small>/月</small></strong>
          <ul>
            <li v-for="feature in plan.features" :key="feature">{{ feature }}</li>
          </ul>
        </article>
      </section>
      <QuotaPanel />
    </div>
  </AppShell>
</template>
