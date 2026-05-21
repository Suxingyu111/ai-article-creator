export type UserRole = 'user' | 'admin'
export type UserStatus = 'active' | 'disabled' | 'deleted'
export type PlanCode = 'free' | 'vip' | 'pro' | 'premium'
export type SubscriptionStatus =
  | 'active'
  | 'past_due'
  | 'cancelled'
  | 'trialing'
  | 'expired'
  | 'refunded'
  | 'revoked'
export type BillingCycle = 'monthly' | 'yearly' | 'lifetime'
export type MembershipTier = 'free' | 'vip' | 'admin'

export interface UserSummary {
  id: string
  email: string
  display_name: string | null
  role: UserRole
  status: UserStatus
  avatar_url?: string | null
  locale: string
  timezone: string
  created_at: string
  last_login_at?: string | null
}

export interface SubscriptionSummary {
  plan: PlanCode
  status: SubscriptionStatus
  billing_cycle?: BillingCycle | null
  current_period_start?: string | null
  current_period_end?: string | null
}

export interface QuotaSummary {
  quota_type: string
  period: string
  limit_value: number
  used_value: number
  remaining_value: number
}

export interface AuthSessionResponse {
  authenticated: boolean
  user?: UserSummary | null
  subscription?: SubscriptionSummary | null
  entitlements: string[]
  quotas: Record<string, QuotaSummary>
  csrf_token?: string | null
}

export interface MembershipQuotaSnapshot {
  mode: 'limited' | 'unlimited'
  period?: string | null
  limit_value?: number | null
  used_value: number
  remaining_value?: number | null
}

export interface MembershipSnapshot {
  tier: MembershipTier
  plan: 'free' | 'vip'
  billing_cycle?: BillingCycle | null
  status: string
  unlimited_usage: boolean
  current_period_end?: string | null
  source: string
  entitlements: string[]
  allowed_providers: string[]
  quotas: Record<string, MembershipQuotaSnapshot>
}

export interface RegisterRequest {
  email: string
  password: string
  display_name?: string | null
}

export interface LoginRequest {
  email: string
  password: string
}

export interface UpdateMeRequest {
  display_name?: string | null
  avatar_url?: string | null
  locale?: string | null
  timezone?: string | null
}

export interface ChangePasswordRequest {
  current_password: string
  new_password: string
}

export interface SessionInfo {
  id: string
  created_at: string
  last_seen_at: string
  idle_expires_at: string
  absolute_expires_at: string
  current: boolean
}
