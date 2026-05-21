import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  createCheckoutSession,
  createCustomerPortalSession,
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
})
