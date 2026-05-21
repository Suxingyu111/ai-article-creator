import { requestJson } from './http'
import type {
  BillingCycle,
  BillingPlan,
  CheckoutSessionResponse,
  CheckoutSessionStatus,
  MembershipSnapshot,
  PaymentRecordRead,
} from '../types/auth'

export function loadMembership() {
  return requestJson<MembershipSnapshot>('/api/billing/membership')
}

export function listBillingPlans() {
  return requestJson<{ plans: BillingPlan[] }>('/api/billing/plans')
}

export function createCheckoutSession(billing_cycle: BillingCycle) {
  return requestJson<CheckoutSessionResponse>('/api/billing/checkout-sessions', {
    method: 'POST',
    body: JSON.stringify({ plan: 'vip', billing_cycle }),
  })
}

export function getCheckoutSessionStatus(sessionId: string) {
  return requestJson<CheckoutSessionStatus>(`/api/billing/checkout-sessions/${sessionId}/status`)
}

export function listPaymentRecords() {
  return requestJson<{ items: PaymentRecordRead[]; next_cursor?: string | null }>(
    '/api/billing/payment-records',
  )
}

export function getPaymentRecord(paymentRecordId: string) {
  return requestJson<PaymentRecordRead>(`/api/billing/payment-records/${paymentRecordId}`)
}

export function createCustomerPortalSession() {
  return requestJson<{ portal_url: string; session_id: string }>(
    '/api/billing/customer-portal-sessions',
    {
      method: 'POST',
    },
  )
}
