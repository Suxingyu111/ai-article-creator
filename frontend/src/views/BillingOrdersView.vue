<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { CreditCard, Document, RefreshRight, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

import { createCustomerPortalSession, listPaymentRecords } from '../api/billing'
import AppShell from '../layouts/AppShell.vue'
import type { PaymentRecordRead } from '../types/auth'

const loading = ref(false)
const portalLoading = ref(false)
const records = ref<PaymentRecordRead[]>([])
const selectedRecord = ref<PaymentRecordRead | null>(null)

const emptyText = computed(() => (loading.value ? '正在读取订单' : '暂无历史订单'))

onMounted(loadRecords)

async function loadRecords() {
  loading.value = true
  try {
    records.value = (await listPaymentRecords()).items
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '读取历史订单失败。')
  } finally {
    loading.value = false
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

function planLabel(record: PaymentRecordRead) {
  if (record.billing_cycle === 'monthly') return 'VIP 月度'
  if (record.billing_cycle === 'yearly') return 'VIP 年度'
  return 'VIP 永久'
}

function statusLabel(status: PaymentRecordRead['status']) {
  const labels: Record<PaymentRecordRead['status'], string> = {
    created: '已创建',
    open: '支付中',
    paid: '已支付',
    active: '已开通',
    past_due: '付款异常',
    failed: '付款失败',
    canceled: '已取消',
    expired: '已过期',
    refunded: '已退款',
    disputed: '争议处理中',
  }
  return labels[status]
}

function statusType(status: PaymentRecordRead['status']) {
  if (status === 'active' || status === 'paid') return 'success'
  if (status === 'open' || status === 'past_due') return 'warning'
  if (status === 'failed' || status === 'refunded' || status === 'disputed') return 'danger'
  return 'info'
}

function formatMoney(amount?: number | null, currency = 'usd') {
  if (amount == null) return '-'
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: currency.toUpperCase(),
    maximumFractionDigits: 0,
  }).format(amount / 100)
}

function formatDate(value?: string | null) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

function periodLabel(record: PaymentRecordRead) {
  if (record.billing_cycle === 'lifetime') return '永久'
  if (!record.period_start && !record.period_end) return '-'
  return `${formatDate(record.period_start)} - ${formatDate(record.period_end)}`
}

function showRecord(record: PaymentRecordRead) {
  selectedRecord.value = record
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Orders</p>
        <h2>历史订单</h2>
      </div>
      <div class="toolbar-actions">
        <el-button :icon="RefreshRight" :loading="loading" @click="loadRecords">刷新</el-button>
        <el-button type="primary" :icon="CreditCard" :loading="portalLoading" @click="openPortal">
          账单门户
        </el-button>
      </div>
    </div>

    <section class="panel">
      <el-table v-loading="loading" :data="records" :empty-text="emptyText" class="orders-table">
        <el-table-column prop="order_no" label="订单号" min-width="150" />
        <el-table-column label="会员计划" min-width="120">
          <template #default="{ row }">{{ planLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="金额" width="110">
          <template #default="{ row }">{{ formatMoney(row.amount_total, row.currency) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="服务周期" min-width="220">
          <template #default="{ row }">{{ periodLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="支付时间" min-width="170">
          <template #default="{ row }">{{ formatDate(row.paid_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220">
          <template #default="{ row }">
            <el-button size="small" :icon="View" @click="showRecord(row)">详情</el-button>
            <el-button
              v-if="row.hosted_invoice_url"
              size="small"
              :icon="Document"
              tag="a"
              :href="row.hosted_invoice_url"
              target="_blank"
            >
              发票
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section v-if="selectedRecord" class="panel order-detail-panel">
      <div class="section-heading">
        <span>订单详情</span>
        <el-button size="small" @click="selectedRecord = null">关闭</el-button>
      </div>
      <dl class="order-detail-list">
        <div>
          <dt>订单号</dt>
          <dd>{{ selectedRecord.order_no }}</dd>
        </div>
        <div>
          <dt>状态</dt>
          <dd>{{ statusLabel(selectedRecord.status) }}</dd>
        </div>
        <div>
          <dt>履约状态</dt>
          <dd>{{ selectedRecord.fulfillment_status }}</dd>
        </div>
        <div>
          <dt>Checkout Session</dt>
          <dd>{{ selectedRecord.stripe_checkout_session_id ?? '-' }}</dd>
        </div>
        <div>
          <dt>Invoice</dt>
          <dd>{{ selectedRecord.stripe_invoice_id ?? '-' }}</dd>
        </div>
        <div>
          <dt>PaymentIntent</dt>
          <dd>{{ selectedRecord.stripe_payment_intent_id ?? '-' }}</dd>
        </div>
        <div v-if="selectedRecord.failure_message">
          <dt>失败原因</dt>
          <dd>{{ selectedRecord.failure_message }}</dd>
        </div>
      </dl>
      <div class="toolbar-actions order-detail-actions">
        <el-button type="primary" :loading="portalLoading" @click="openPortal">打开账单门户</el-button>
      </div>
    </section>
  </AppShell>
</template>
