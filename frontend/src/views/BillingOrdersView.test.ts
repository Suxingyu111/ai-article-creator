import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, inject, provide } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import BillingOrdersView from './BillingOrdersView.vue'
import { listPaymentRecords } from '../api/billing'
import type { PaymentRecordRead } from '../types/auth'

const tableRowKey = Symbol('tableRow')

vi.mock('../api/billing', () => ({
  createCustomerPortalSession: vi.fn(),
  listPaymentRecords: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

describe('BillingOrdersView', () => {
  beforeEach(() => {
    vi.mocked(listPaymentRecords).mockReset()
    vi.mocked(listPaymentRecords).mockResolvedValue({
      items: [paymentRecord()],
      next_cursor: null,
    })
  })

  it('keeps the orders page focused on history without a billing portal entry', async () => {
    const wrapper = mount(BillingOrdersView, {
      global: {
        stubs: elementStubs(),
        directives: {
          loading: {},
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('.page-header').text()).toContain('历史订单')
    expect(wrapper.find('.toolbar-actions').text()).toContain('刷新')
    expect(wrapper.find('.toolbar-actions').text()).not.toContain('账单门户')
    expect(wrapper.text()).not.toContain('打开账单门户')

    await wrapper.find('[data-test="order-detail-button"]').trigger('click')

    expect(wrapper.find('.order-detail-panel').text()).toContain('订单详情')
    expect(wrapper.find('.order-detail-panel').text()).not.toContain('打开账单门户')
  })
})

function paymentRecord(): PaymentRecordRead {
  return {
    id: 'pay_123',
    order_no: 'ORD-20260523-001',
    plan: 'vip',
    billing_cycle: 'monthly',
    mode: 'subscription',
    status: 'active',
    fulfillment_status: 'fulfilled',
    amount_total: 1900,
    currency: 'usd',
    period_start: '2026-05-01T00:00:00Z',
    period_end: '2026-06-01T00:00:00Z',
    paid_at: '2026-05-01T00:00:00Z',
    hosted_invoice_url: null,
    invoice_pdf: null,
    stripe_checkout_session_id: 'cs_123',
    stripe_subscription_id: 'sub_123',
    stripe_invoice_id: 'in_123',
    stripe_payment_intent_id: 'pi_123',
    failure_code: null,
    failure_message: null,
    created_at: '2026-05-01T00:00:00Z',
    updated_at: '2026-05-01T00:00:00Z',
  }
}

function elementStubs() {
  return {
    ElButton: {
      props: ['loading'],
      template: '<button type="button" :disabled="loading"><slot /></button>',
    },
    ElTable: defineComponent({
      props: ['data', 'emptyText'],
      setup(props, { slots }) {
        return () =>
          h(
            'section',
            props.data.length
              ? props.data.map((row: PaymentRecordRead) =>
                  h(TableRowProvider, { key: row.id, row }, () => slots.default?.()),
                )
              : h('div', props.emptyText),
          )
      },
    }),
    ElTableColumn: defineComponent({
      props: ['prop', 'label'],
      setup(props, { slots }) {
        const row = inject<PaymentRecordRead>(tableRowKey)
        return () =>
          h('div', slots.default ? slots.default({ row }) : props.prop && row ? String(row[props.prop]) : '')
      },
    }),
    ElTag: { template: '<span><slot /></span>' },
  }
}

const TableRowProvider = defineComponent({
  props: {
    row: { type: Object, required: true },
  },
  setup(props, { slots }) {
    provide(tableRowKey, props.row as PaymentRecordRead)
    return () => h('article', slots.default?.())
  },
})
