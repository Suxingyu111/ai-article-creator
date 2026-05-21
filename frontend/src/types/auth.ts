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
export type PaymentRecordStatus =
  | 'created'
  | 'open'
  | 'paid'
  | 'active'
  | 'past_due'
  | 'failed'
  | 'canceled'
  | 'expired'
  | 'refunded'
  | 'disputed'
export type PaymentFulfillmentStatus = 'pending' | 'fulfilled' | 'failed' | 'reverted' | 'ignored'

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

export interface BillingPlan {
  plan: 'vip'
  billing_cycle: BillingCycle
  name: string
  amount: number
  currency: string
  mode: 'subscription' | 'payment'
  features: string[]
}

export interface CheckoutSessionResponse {
  checkout_url: string
  session_id: string
  payment_record_id?: string | null
  order_no?: string | null
}

export interface CheckoutSessionStatus {
  session_id: string
  payment_record_id: string
  order_no: string
  status: PaymentRecordStatus
  fulfillment_status: PaymentFulfillmentStatus
  membership?: MembershipSnapshot | null
}

export interface PaymentRecordRead {
  id: string
  order_no: string
  plan: 'vip'
  billing_cycle: BillingCycle
  mode: 'subscription' | 'payment'
  status: PaymentRecordStatus
  fulfillment_status: PaymentFulfillmentStatus
  amount_total?: number | null
  currency?: string | null
  period_start?: string | null
  period_end?: string | null
  paid_at?: string | null
  hosted_invoice_url?: string | null
  invoice_pdf?: string | null
  stripe_checkout_session_id?: string | null
  stripe_subscription_id?: string | null
  stripe_invoice_id?: string | null
  stripe_payment_intent_id?: string | null
  failure_code?: string | null
  failure_message?: string | null
  created_at: string
  updated_at: string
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
