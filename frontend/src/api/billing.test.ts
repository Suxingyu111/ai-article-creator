import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  createCheckoutSession,
  createCustomerPortalSession,
  getCheckoutSessionStatus,
  listBillingPlans,
  listPaymentRecords,
  loadMembership,
} from './billing'

describe('billing API client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loads the current membership snapshot', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          tier: 'vip',
          plan: 'vip',
          billing_cycle: 'yearly',
          status: 'active',
          unlimited_usage: true,
          source: 'stripe_subscription',
          entitlements: ['ai_image_generation'],
          allowed_providers: ['svg', 'nano_banana'],
          quotas: {
            article_generation: { mode: 'unlimited', used_value: 12 },
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const membership = await loadMembership()

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/billing/membership'),
      expect.objectContaining({ credentials: 'include' }),
    )
    expect(membership.tier).toBe('vip')
    expect(membership.quotas.article_generation.mode).toBe('unlimited')
  })

  it('creates checkout and portal sessions', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ checkout_url: 'https://checkout.example', session_id: 'cs_1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ portal_url: 'https://portal.example', session_id: 'bps_1' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    vi.stubGlobal('fetch', fetchMock)

    await createCheckoutSession('yearly')
    await createCustomerPortalSession()

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('/api/billing/checkout-sessions'),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ plan: 'vip', billing_cycle: 'yearly' }),
      }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      expect.stringContaining('/api/billing/customer-portal-sessions'),
      expect.objectContaining({ method: 'POST' }),
    )
  })

  it('loads plans, checkout status, and payment records', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            plans: [
              {
                plan: 'vip',
                billing_cycle: 'monthly',
                name: 'VIP 月度',
                amount: 1900,
                currency: 'usd',
                mode: 'subscription',
                features: ['不限文章生成'],
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            session_id: 'cs_1',
            payment_record_id: 'pay_1',
            order_no: 'AIAC1',
            status: 'active',
            fulfillment_status: 'fulfilled',
            membership: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: 'pay_1',
                order_no: 'AIAC1',
                plan: 'vip',
                billing_cycle: 'monthly',
                mode: 'subscription',
                status: 'active',
                fulfillment_status: 'fulfilled',
                amount_total: 1900,
                currency: 'usd',
              },
            ],
            next_cursor: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
    vi.stubGlobal('fetch', fetchMock)

    const plans = await listBillingPlans()
    const status = await getCheckoutSessionStatus('cs_1')
    const records = await listPaymentRecords()

    expect(plans.plans[0].billing_cycle).toBe('monthly')
    expect(status.fulfillment_status).toBe('fulfilled')
    expect(records.items[0].order_no).toBe('AIAC1')
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('/api/billing/plans'),
      expect.objectContaining({ credentials: 'include' }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      expect.stringContaining('/api/billing/checkout-sessions/cs_1/status'),
      expect.objectContaining({ credentials: 'include' }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      expect.stringContaining('/api/billing/payment-records'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })
})
