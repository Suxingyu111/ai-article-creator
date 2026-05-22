import { requestJson } from './http'
import type {
  BillingCycle,
  MembershipSnapshot,
  QuotaSummary,
  SubscriptionSummary,
  UserSummary,
} from '../types/auth'

export interface MembershipGrantRead {
  id: string
  user_id: string
  plan: 'vip'
  billing_cycle: string
  source: string
  source_id?: string | null
  starts_at: string
  ends_at?: string | null
  revoked_at?: string | null
  revoked_reason?: string | null
}

export interface AdminUserListItem extends UserSummary {
  subscription?: SubscriptionSummary | null
  membership?: MembershipSnapshot | null
  membership_grants: MembershipGrantRead[]
  quota_remaining: Record<string, number>
}

export interface AdminUserListResponse {
  items: AdminUserListItem[]
  total: number
}

export interface AdminUserDetail {
  user: UserSummary
  subscription?: SubscriptionSummary | null
  membership?: MembershipSnapshot | null
  membership_grants: MembershipGrantRead[]
  quotas: Record<string, QuotaSummary>
  entitlements: string[]
  recent_security_events: Array<Record<string, unknown>>
}

export interface AdminMembershipUsageSummaryItem {
  membership_tier: string
  usage_type: string
  provider?: string | null
  amount: number
  estimated_cost_usd?: number | null
}

export interface AdminMembershipUsageEvent {
  id: string
  user_id: string
  membership_tier: string
  usage_type: string
  provider?: string | null
  run_id?: string | null
  amount: number
  estimated_cost_usd?: number | null
  created_at: string
}

export interface AdminMembershipUsageResponse {
  summary: AdminMembershipUsageSummaryItem[]
  recent_events: AdminMembershipUsageEvent[]
}

export interface AdminStripeWebhookFailure {
  id: string
  event_type: string
  error_message?: string | null
  created_at: string
  updated_at: string
}

export interface AdminStripeWebhookFailureListResponse {
  items: AdminStripeWebhookFailure[]
  total: number
}

export interface AdminAgentMetricsQuery {
  from?: string
  to?: string
  agent_name?: string
  status?: string
  granularity?: 'none' | 'hour' | 'day'
  refresh?: boolean
}

export interface AdminAgentMetricsResponse {
  window: {
    from: string
    to: string
    cache_hit: boolean
    cache_ttl_seconds?: number | null
    cache_unavailable: boolean
  }
  overall: {
    execution_count: number
    success_count: number
    failed_count: number
    success_rate: number
    failure_rate: number
    avg_duration_ms?: number | null
    max_duration_ms?: number | null
    total_duration_ms: number
    prompt_tokens: number
    completion_tokens: number
    cost_usd: string
  }
  by_agent: Array<{
    agent_name: string
    execution_count: number
    success_count: number
    failed_count: number
    success_rate: number
    avg_duration_ms?: number | null
    max_duration_ms?: number | null
    cost_usd: string
  }>
  errors: Array<{
    agent_name: string
    error_code: string
    count: number
  }>
}

export function listAdminUsers() {
  return requestJson<AdminUserListResponse>('/api/admin/users')
}

export function loadAdminMembershipUsage() {
  return requestJson<AdminMembershipUsageResponse>('/api/admin/membership-usage')
}

export function loadAdminStripeWebhookFailures() {
  return requestJson<AdminStripeWebhookFailureListResponse>('/api/admin/stripe/webhook-failures')
}

export function loadAdminAgentMetrics(query: AdminAgentMetricsQuery = {}) {
  const params = new URLSearchParams()
  if (query.from) params.set('from', query.from)
  if (query.to) params.set('to', query.to)
  if (query.agent_name) params.set('agent_name', query.agent_name)
  if (query.status) params.set('status', query.status)
  if (query.granularity) params.set('granularity', query.granularity)
  if (query.refresh) params.set('refresh', 'true')
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return requestJson<AdminAgentMetricsResponse>(`/api/admin/agent-metrics${suffix}`, {
    method: 'GET',
  })
}

export function getAdminUser(userId: string) {
  return requestJson<AdminUserDetail>(`/api/admin/users/${userId}`)
}

export function disableAdminUser(userId: string, reason: string) {
  return requestJson<UserSummary>(`/api/admin/users/${userId}/disable`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export function enableAdminUser(userId: string, reason: string) {
  return requestJson<UserSummary>(`/api/admin/users/${userId}/enable`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export function adjustAdminQuota(userId: string, quota_type: string, amount: number, reason: string) {
  return requestJson<{ user_id: string; balance: QuotaSummary }>(
    `/api/admin/users/${userId}/quota-adjustments`,
    {
      method: 'POST',
      body: JSON.stringify({ quota_type, amount, reason }),
    },
  )
}

export function grantAdminMembership(
  userId: string,
  billing_cycle: BillingCycle,
  reason: string,
  ends_at: string | null = null,
) {
  return requestJson<{ user_id: string; grant: MembershipGrantRead; membership: MembershipSnapshot }>(
    `/api/admin/users/${userId}/membership-grants`,
    {
      method: 'POST',
      body: JSON.stringify({ plan: 'vip', billing_cycle, ends_at, reason }),
    },
  )
}

export function revokeAdminMembership(userId: string, grantId: string, reason: string) {
  return requestJson<{ user_id: string; grant: MembershipGrantRead; membership: MembershipSnapshot }>(
    `/api/admin/users/${userId}/membership-grants/${grantId}/revoke`,
    {
      method: 'POST',
      body: JSON.stringify({ reason }),
    },
  )
}
