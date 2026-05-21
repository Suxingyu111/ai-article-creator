<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { CreditCard, Link, Star } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { createCheckoutSession, createCustomerPortalSession } from '../api/billing'
import QuotaPanel from '../components/QuotaPanel.vue'
import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'
import type { BillingCycle } from '../types/auth'

const auth = useAuthStore()
const loadingCycle = ref<BillingCycle | null>(null)
const portalLoading = ref(false)

const plans = [
  {
    cycle: 'monthly' as const,
    name: 'VIP 月度',
    price: '$19',
    suffix: '/月',
    highlight: false,
    features: ['不限文章生成', '全部图片来源', 'AI 生图和高级导出'],
  },
  {
    cycle: 'yearly' as const,
    name: 'VIP 年度',
    price: '$190',
    suffix: '/年',
    highlight: true,
    features: ['不限文章生成', '全部图片来源', '优先队列和更高并发'],
  },
  {
    cycle: 'lifetime' as const,
    name: 'VIP 永久',
    price: '$399',
    suffix: '一次性',
    highlight: false,
    features: ['永久 VIP 权益', '全部图片来源', '长期版本和素材能力'],
  },
]

const currentLabel = computed(() => {
  if (auth.membership?.tier === 'admin') return '管理员无限制'
  if (auth.membership?.tier === 'vip') {
    const cycle = auth.membership.billing_cycle
    if (cycle === 'monthly') return 'VIP 月度会员'
    if (cycle === 'yearly') return 'VIP 年度会员'
    if (cycle === 'lifetime') return 'VIP 永久会员'
    return 'VIP 会员'
  }
  return '免费用户'
})

const providerSummary = computed(() => auth.membership?.allowed_providers.join(' / ') || '读取中')

onMounted(() => {
  auth.refreshMembership()
})

async function startCheckout(cycle: BillingCycle) {
  loadingCycle.value = cycle
  try {
    const session = await createCheckoutSession(cycle)
    window.location.href = session.checkout_url
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '创建支付会话失败。')
  } finally {
    loadingCycle.value = null
  }
}

async function openPortal() {
  portalLoading.value = true
  try {
    const session = await createCustomerPortalSession()
    window.location.href = session.portal_url
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '打开账单门户失败。')
  } finally {
    portalLoading.value = false
  }
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Billing</p>
        <h2>会员中心</h2>
      </div>
      <el-button type="primary" :icon="CreditCard" :loading="portalLoading" @click="openPortal">
        打开账单门户
      </el-button>
    </div>

    <section class="panel current-plan">
      <span>当前计划</span>
      <strong>{{ currentLabel }}</strong>
      <small>{{ auth.membership?.status ?? auth.subscription?.status ?? 'active' }}</small>
      <el-tag v-if="auth.membership?.unlimited_usage" effect="plain" type="success">不限次数</el-tag>
    </section>

    <div class="workspace-grid two-column">
      <section class="plan-grid">
        <article
          v-for="plan in plans"
          :key="plan.name"
          class="plan-card"
          :class="{ featured: plan.highlight }"
        >
          <div class="section-heading">
            <span>{{ plan.name }}</span>
            <el-icon v-if="plan.highlight"><Star /></el-icon>
          </div>
          <strong>{{ plan.price }}<small>{{ plan.suffix }}</small></strong>
          <ul>
            <li v-for="feature in plan.features" :key="feature">{{ feature }}</li>
          </ul>
          <el-button
            class="full-width"
            type="primary"
            :icon="Link"
            :loading="loadingCycle === plan.cycle"
            @click="startCheckout(plan.cycle)"
          >
            购买{{ plan.name }}
          </el-button>
        </article>
      </section>
      <QuotaPanel />
    </div>

    <section class="panel provider-access">
      <div class="section-heading">
        <span>图片来源权限</span>
        <el-tag effect="plain">{{ auth.membership?.tier ?? 'free' }}</el-tag>
      </div>
      <p>{{ providerSummary }}</p>
    </section>
  </AppShell>
</template>
