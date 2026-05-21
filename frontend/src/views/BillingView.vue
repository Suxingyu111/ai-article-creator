<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { CreditCard, Link, List, Refresh, Star } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import {
  createCheckoutSession,
  createCustomerPortalSession,
  getCheckoutSessionStatus,
  listBillingPlans,
} from '../api/billing'
import QuotaPanel from '../components/QuotaPanel.vue'
import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'
import type { BillingCycle, BillingPlan, CheckoutSessionStatus } from '../types/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const loadingCycle = ref<BillingCycle | null>(null)
const portalLoading = ref(false)
const plansLoading = ref(false)
const plans = ref<BillingPlan[]>([])
const checkoutStatus = ref<CheckoutSessionStatus | null>(null)
const statusLoading = ref(false)

const fallbackPlans: BillingPlan[] = [
  {
    plan: 'vip',
    billing_cycle: 'monthly',
    name: 'VIP 月度',
    amount: 1900,
    currency: 'usd',
    mode: 'subscription',
    features: ['不限文章生成', '全部图片来源', 'AI 生图和高级导出'],
  },
  {
    plan: 'vip',
    billing_cycle: 'yearly',
    name: 'VIP 年度',
    amount: 19000,
    currency: 'usd',
    mode: 'subscription',
    features: ['不限文章生成', '全部图片来源', '优先队列和更高并发'],
  },
  {
    plan: 'vip',
    billing_cycle: 'lifetime',
    name: 'VIP 永久',
    amount: 39900,
    currency: 'usd',
    mode: 'payment',
    features: ['永久 VIP 权益', '全部图片来源', '长期版本和素材能力'],
  },
]

const displayPlans = computed(() => (plans.value.length > 0 ? plans.value : fallbackPlans))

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

const paymentNotice = computed(() => {
  if (checkoutStatus.value?.fulfillment_status === 'fulfilled') return 'VIP 已开通'
  if (checkoutStatus.value?.status === 'failed') return '支付失败'
  if (checkoutStatus.value?.status === 'expired') return '支付会话已过期'
  if (route.query.checkout === 'cancel') return '已取消支付'
  if (route.query.checkout === 'success') return '支付确认中'
  if (auth.membership?.status === 'past_due') return '付款异常'
  return ''
})

onMounted(async () => {
  await Promise.all([auth.refreshMembership(), loadPlans()])
  await handleCheckoutReturn()
})

async function loadPlans() {
  plansLoading.value = true
  try {
    plans.value = (await listBillingPlans()).plans
  } catch {
    plans.value = fallbackPlans
  } finally {
    plansLoading.value = false
  }
}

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

async function handleCheckoutReturn() {
  const sessionId = typeof route.query.session_id === 'string' ? route.query.session_id : ''
  if (route.query.checkout === 'cancel') {
    ElMessage.info('支付已取消。')
    return
  }
  if (!sessionId || route.query.checkout !== 'success') return
  await pollCheckoutStatus(sessionId)
}

async function pollCheckoutStatus(sessionId: string) {
  statusLoading.value = true
  const deadline = Date.now() + 30_000
  try {
    while (Date.now() <= deadline) {
      checkoutStatus.value = await getCheckoutSessionStatus(sessionId)
      if (checkoutStatus.value.fulfillment_status === 'fulfilled') {
        await auth.refreshMembership()
        ElMessage.success('VIP 已开通。')
        await router.replace({ path: '/billing' })
        return
      }
      if (['failed', 'canceled', 'expired', 'refunded', 'disputed'].includes(checkoutStatus.value.status)) {
        return
      }
      await wait(2000)
    }
    ElMessage.info('支付已提交，会员开通可能稍有延迟。')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '查询支付状态失败。')
  } finally {
    statusLoading.value = false
  }
}

function wait(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function formatMoney(amount: number, currency: string) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: currency.toUpperCase(),
    maximumFractionDigits: 0,
  }).format(amount / 100)
}

function cycleSuffix(plan: BillingPlan) {
  if (plan.billing_cycle === 'monthly') return '/月'
  if (plan.billing_cycle === 'yearly') return '/年'
  return '一次性'
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Billing</p>
        <h2>会员中心</h2>
      </div>
      <div class="toolbar-actions">
        <el-button :icon="List" @click="$router.push('/billing/orders')">历史订单</el-button>
        <el-button type="primary" :icon="CreditCard" :loading="portalLoading" @click="openPortal">
          打开账单门户
        </el-button>
      </div>
    </div>

    <section v-if="paymentNotice" class="panel payment-status-panel">
      <div>
        <span>支付状态</span>
        <strong>{{ paymentNotice }}</strong>
        <small v-if="checkoutStatus">订单号 {{ checkoutStatus.order_no }}</small>
      </div>
      <el-tag v-if="statusLoading" effect="plain" type="warning">
        <el-icon><Refresh /></el-icon>
        确认中
      </el-tag>
      <el-button
        v-if="auth.membership?.status === 'past_due'"
        :icon="CreditCard"
        :loading="portalLoading"
        @click="openPortal"
      >
        更新支付方式
      </el-button>
    </section>

    <section class="panel current-plan">
      <span>当前计划</span>
      <strong>{{ currentLabel }}</strong>
      <small>{{ auth.membership?.status ?? auth.subscription?.status ?? 'active' }}</small>
      <el-tag v-if="auth.membership?.unlimited_usage" effect="plain" type="success">不限次数</el-tag>
    </section>

    <div class="workspace-grid two-column">
      <section v-loading="plansLoading" class="plan-grid">
        <article
          v-for="plan in displayPlans"
          :key="plan.billing_cycle"
          class="plan-card"
          :class="{ featured: plan.billing_cycle === 'yearly' }"
        >
          <div class="section-heading">
            <span>{{ plan.name }}</span>
            <el-icon v-if="plan.billing_cycle === 'yearly'"><Star /></el-icon>
          </div>
          <strong>{{ formatMoney(plan.amount, plan.currency) }}<small>{{ cycleSuffix(plan) }}</small></strong>
          <ul>
            <li v-for="feature in plan.features" :key="feature">{{ feature }}</li>
          </ul>
          <el-button
            class="full-width"
            type="primary"
            :icon="Link"
            :loading="loadingCycle === plan.billing_cycle"
            @click="startCheckout(plan.billing_cycle)"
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
