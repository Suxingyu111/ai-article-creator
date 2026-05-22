<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, WarningFilled } from '@element-plus/icons-vue'

import {
  adjustAdminQuota,
  disableAdminUser,
  enableAdminUser,
  grantAdminMembership,
  loadAdminAgentMetrics,
  loadAdminMembershipUsage,
  loadAdminStripeWebhookFailures,
  listAdminUsers,
  revokeAdminMembership,
  type AdminAgentMetricsResponse,
  type AdminMembershipUsageSummaryItem,
  type AdminStripeWebhookFailure,
  type AdminUserListItem,
} from '../api/admin'
import AppShell from '../layouts/AppShell.vue'

const users = ref<AdminUserListItem[]>([])
const usageSummary = ref<AdminMembershipUsageSummaryItem[]>([])
const webhookFailures = ref<AdminStripeWebhookFailure[]>([])
const agentMetrics = ref<AdminAgentMetricsResponse | null>(null)
const loading = ref(false)

async function loadUsers() {
  loading.value = true
  try {
    const [response, usage, failures, metrics] = await Promise.all([
      listAdminUsers(),
      loadAdminMembershipUsage(),
      loadAdminStripeWebhookFailures(),
      loadAdminAgentMetrics(),
    ])
    users.value = response.items
    usageSummary.value = usage.summary
    webhookFailures.value = failures.items
    agentMetrics.value = metrics
  } finally {
    loading.value = false
  }
}

async function disableUser(user: AdminUserListItem) {
  await disableAdminUser(user.id, '后台手动禁用账号')
  ElMessage.success('账号已禁用。')
  await loadUsers()
}

async function enableUser(user: AdminUserListItem) {
  await enableAdminUser(user.id, '后台手动恢复账号')
  ElMessage.success('账号已恢复。')
  await loadUsers()
}

async function compensateQuota(user: AdminUserListItem) {
  await adjustAdminQuota(user.id, 'article_generation', 1, '后台人工补偿')
  ElMessage.success('已补偿 1 次文章生成额度。')
  await loadUsers()
}

async function grantLifetimeVip(user: AdminUserListItem) {
  await grantAdminMembership(user.id, 'lifetime', '后台授予永久 VIP')
  ElMessage.success('已授予永久 VIP。')
  await loadUsers()
}

async function revokeLatestMembership(user: AdminUserListItem) {
  const grant = user.membership_grants.find((item) => !item.revoked_at)
  if (!grant) {
    ElMessage.warning('当前用户没有可撤销的内部会员授权。')
    return
  }
  await revokeAdminMembership(user.id, grant.id, '后台撤销会员授权')
  ElMessage.success('已撤销会员授权。')
  await loadUsers()
}

function formatDuration(durationMs?: number | null) {
  if (!durationMs) return '-'
  if (durationMs < 1000) return `${durationMs}ms`
  return `${(durationMs / 1000).toFixed(1)}s`
}

onMounted(loadUsers)
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Admin</p>
        <h2>管理后台</h2>
      </div>
      <el-button :icon="Refresh" :loading="loading" @click="loadUsers">刷新</el-button>
    </div>

    <div class="metric-grid">
      <article class="metric-card">
        <span>用户总数</span>
        <strong>{{ users.length }}</strong>
        <small>真实后台数据</small>
      </article>
      <article class="metric-card">
        <span>活跃账号</span>
        <strong>{{ users.filter((user) => user.status === 'active').length }}</strong>
        <small>可登录和创作</small>
      </article>
      <article class="metric-card">
        <span>管理员</span>
        <strong>{{ users.filter((user) => user.role === 'admin').length }}</strong>
        <small>受审计保护</small>
      </article>
      <article class="metric-card">
        <span>VIP 用量</span>
        <strong>{{ usageSummary.reduce((total, item) => total + item.amount, 0) }}</strong>
        <small>不限额度场景</small>
      </article>
      <article class="metric-card">
        <span>Webhook 失败</span>
        <strong>{{ webhookFailures.length }}</strong>
        <small>需人工复核</small>
      </article>
      <article class="metric-card">
        <span>Agent 成功率</span>
        <strong>{{ Math.round((agentMetrics?.overall.success_rate ?? 0) * 100) }}%</strong>
        <small>{{ agentMetrics?.overall.execution_count ?? 0 }} 次执行</small>
      </article>
      <article class="metric-card">
        <span>Agent 平均耗时</span>
        <strong>{{ formatDuration(agentMetrics?.overall.avg_duration_ms) }}</strong>
        <small>缓存 {{ agentMetrics?.window.cache_hit ? '命中' : '未命中' }}</small>
      </article>
    </div>

    <el-table :data="users" class="data-table">
      <el-table-column prop="email" label="邮箱" min-width="220" />
      <el-table-column prop="display_name" label="显示名称" min-width="140" />
      <el-table-column prop="role" label="角色" width="100" />
      <el-table-column label="状态" width="120">
        <template #default="{ row }">
          <el-tag :type="row.status === 'active' ? 'success' : 'danger'" effect="plain">
            {{ row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="会员" width="120">
        <template #default="{ row }">
          {{ row.membership?.tier ?? row.subscription?.plan ?? 'free' }}
        </template>
      </el-table-column>
      <el-table-column label="文章额度" width="120">
        <template #default="{ row }">
          {{ row.membership?.unlimited_usage ? '不限' : (row.quota_remaining.article_generation ?? 0) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="280" align="right">
        <template #default="{ row }">
          <el-button size="small" @click="compensateQuota(row)">补偿额度</el-button>
          <el-button size="small" type="primary" @click="grantLifetimeVip(row)">
            永久 VIP
          </el-button>
          <el-button size="small" @click="revokeLatestMembership(row)">撤销会员</el-button>
          <el-button
            v-if="row.status === 'active'"
            size="small"
            type="danger"
            :icon="WarningFilled"
            @click="disableUser(row)"
          >
            禁用
          </el-button>
          <el-button v-else size="small" type="primary" @click="enableUser(row)">恢复</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="workspace-grid two-column admin-ops-grid">
      <section class="panel">
        <div class="panel-heading">
          <h3>会员用量</h3>
          <small>VIP 和管理员不扣额度的真实使用记录</small>
        </div>
        <el-table :data="usageSummary" size="small" empty-text="暂无会员用量">
          <el-table-column prop="membership_tier" label="层级" width="90" />
          <el-table-column prop="usage_type" label="能力" min-width="150" />
          <el-table-column prop="provider" label="来源" min-width="120" />
          <el-table-column prop="amount" label="次数" width="90" align="right" />
        </el-table>
      </section>

      <section class="panel">
        <div class="panel-heading">
          <h3>Webhook 失败</h3>
          <small>Stripe 事件处理失败入口</small>
        </div>
        <el-table :data="webhookFailures" size="small" empty-text="暂无失败事件">
          <el-table-column prop="event_type" label="事件" min-width="180" />
          <el-table-column prop="error_message" label="错误" min-width="220" />
          <el-table-column prop="updated_at" label="更新时间" min-width="180" />
        </el-table>
      </section>

      <section class="panel">
        <div class="panel-heading">
          <h3>智能体耗时</h3>
          <small>按 Agent 聚合的执行耗时、成功率和成本</small>
        </div>
        <el-table :data="agentMetrics?.by_agent ?? []" size="small" empty-text="暂无智能体日志">
          <el-table-column prop="agent_name" label="智能体" min-width="160" />
          <el-table-column prop="execution_count" label="次数" width="80" align="right" />
          <el-table-column label="成功率" width="100" align="right">
            <template #default="{ row }">
              {{ Math.round(row.success_rate * 100) }}%
            </template>
          </el-table-column>
          <el-table-column label="平均耗时" width="120" align="right">
            <template #default="{ row }">
              {{ formatDuration(row.avg_duration_ms) }}
            </template>
          </el-table-column>
          <el-table-column prop="cost_usd" label="成本 USD" width="120" align="right" />
        </el-table>
      </section>
    </div>
  </AppShell>
</template>
