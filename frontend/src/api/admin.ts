import { requestJson } from './http'
import type { QuotaSummary, SubscriptionSummary, UserSummary } from '../types/auth'

export interface AdminUserListItem extends UserSummary {
  subscription?: SubscriptionSummary | null
  quota_remaining: Record<string, number>
}

export interface AdminUserListResponse {
  items: AdminUserListItem[]
  total: number
}

export interface AdminUserDetail {
  user: UserSummary
  subscription?: SubscriptionSummary | null
  quotas: Record<string, QuotaSummary>
  entitlements: string[]
  recent_security_events: Array<Record<string, unknown>>
}

export function listAdminUsers() {
  return requestJson<AdminUserListResponse>('/api/admin/users')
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
