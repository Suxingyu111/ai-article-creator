import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import BillingView from './BillingView.vue'
import { listBillingPlans, loadMembership } from '../api/billing'
import { useAuthStore } from '../stores/auth'

const push = vi.fn()
const replace = vi.fn()
const routeState = vi.hoisted(() => ({
  query: {} as Record<string, string>,
}))

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push, replace }),
}))

vi.mock('../api/billing', () => ({
  createCheckoutSession: vi.fn(),
  createCustomerPortalSession: vi.fn(),
  getCheckoutSessionStatus: vi.fn(),
  listBillingPlans: vi.fn(),
  loadMembership: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

vi.mock('../components/QuotaPanel.vue', () => ({
  default: { template: '<aside data-test="quota-panel" />' },
}))

describe('BillingView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    routeState.query = {}
    push.mockReset()
    replace.mockReset()
    vi.mocked(listBillingPlans).mockResolvedValue({ plans: [] })
    vi.mocked(loadMembership).mockResolvedValue({
      tier: 'admin',
      plan: 'admin',
      billing_cycle: null,
      status: 'active',
      unlimited_usage: true,
      current_period_end: null,
      source: 'system',
      entitlements: [],
      allowed_providers: ['pexels', 'mermaid', 'iconify', 'svg'],
      quotas: {},
    })

    const auth = useAuthStore()
    auth.$patch({
      authenticated: true,
      user: {
        id: 'user_123',
        email: 'admin@example.com',
        display_name: 'admin',
        role: 'admin',
        status: 'active',
        avatar_url: null,
        locale: 'zh-CN',
        timezone: 'Asia/Shanghai',
        created_at: '2026-05-23T00:00:00Z',
        last_login_at: '2026-05-23T01:00:00Z',
      },
    })
  })

  it('keeps the member center header focused on history without a billing portal entry', async () => {
    const wrapper = mount(BillingView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    const headerActions = wrapper.find('.page-header .toolbar-actions')
    expect(headerActions.text()).toContain('历史订单')
    expect(headerActions.text()).not.toContain('打开账单门户')
  })
})

function elementStubs() {
  return {
    ElButton: {
      props: ['loading'],
      template: '<button type="button" :disabled="loading"><slot /></button>',
    },
    ElIcon: { template: '<span><slot /></span>' },
    ElTag: { template: '<span><slot /></span>' },
  }
}
