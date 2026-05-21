import { requestJson } from './http'
import type { BillingCycle, MembershipSnapshot } from '../types/auth'

export function loadMembership() {
  return requestJson<MembershipSnapshot>('/api/billing/membership')
}

export function createCheckoutSession(billing_cycle: BillingCycle) {
  return requestJson<{ checkout_url: string; session_id: string }>('/api/billing/checkout-sessions', {
    method: 'POST',
    body: JSON.stringify({ plan: 'vip', billing_cycle }),
  })
}

export function createCustomerPortalSession() {
  return requestJson<{ portal_url: string; session_id: string }>(
    '/api/billing/customer-portal-sessions',
    {
      method: 'POST',
    },
  )
}
