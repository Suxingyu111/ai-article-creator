import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AuthView from './AuthView.vue'
import { login, register } from '../api/auth'
import { loadMembership } from '../api/billing'

const push = vi.fn()
const routeState = vi.hoisted(() => ({
  query: {} as Record<string, string>,
}))

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push }),
}))

vi.mock('../api/auth', () => ({
  login: vi.fn(),
  register: vi.fn(),
}))

vi.mock('../api/billing', () => ({
  loadMembership: vi.fn(),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

describe('AuthView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    push.mockReset()
    routeState.query = {}
    vi.mocked(login).mockReset()
    vi.mocked(login).mockResolvedValue(authSession())
    vi.mocked(register).mockReset()
    vi.mocked(register).mockResolvedValue(authSession())
    vi.mocked(loadMembership).mockReset()
    vi.mocked(loadMembership).mockResolvedValue({
      tier: 'vip',
      plan: 'vip',
      billing_cycle: 'monthly',
      status: 'active',
      unlimited_usage: false,
      current_period_end: null,
      source: 'stripe',
      entitlements: [],
      allowed_providers: ['svg'],
      quotas: {},
    })
  })

  it('keeps login and register forms empty by default', async () => {
    const wrapper = mount(AuthView, {
      global: {
        stubs: elementStubs(),
      },
    })

    const inputs = wrapper.findAll('input')
    expect(inputs.map((input) => input.element.value)).toEqual(['', ''])

    await clickButton(wrapper, '注册')

    const registerInputs = wrapper.findAll('input')
    expect(registerInputs.map((input) => input.element.value)).toEqual(['', '', ''])
  })

  it('sends users to the home page after login even when a redirect query exists', async () => {
    routeState.query = { redirect: '/workspace' }
    const wrapper = mount(AuthView, {
      global: {
        stubs: elementStubs(),
      },
    })

    await clickButton(wrapper, '登录', 'last')
    await flushPromises()

    expect(login).toHaveBeenCalledWith({
      email: '',
      password: '',
    })
    expect(push).toHaveBeenCalledWith('/')
    expect(push).not.toHaveBeenCalledWith('/workspace')
    expect(push).not.toHaveBeenCalledWith('/articles')
  })

  it('sends newly registered users to the home page', async () => {
    const wrapper = mount(AuthView, {
      global: {
        stubs: elementStubs(),
      },
    })

    await clickButton(wrapper, '注册')
    await clickButton(wrapper, '创建账号')
    await flushPromises()

    expect(register).toHaveBeenCalledWith({
      email: '',
      password: '',
      display_name: '',
    })
    expect(push).toHaveBeenCalledWith('/')
    expect(push).not.toHaveBeenCalledWith('/articles')
  })
})

function authSession() {
  return {
    authenticated: true,
    user: {
      id: 'user_123',
      email: 'creator@example.com',
      display_name: '内容创作者',
      role: 'user' as const,
      status: 'active' as const,
      avatar_url: null,
      locale: 'zh-CN',
      timezone: 'Asia/Shanghai',
      created_at: '2026-05-23T00:00:00Z',
      last_login_at: '2026-05-23T00:00:00Z',
    },
    subscription: null,
    entitlements: [],
    quotas: {},
    csrf_token: 'csrf_123',
  }
}

async function clickButton(
  wrapper: ReturnType<typeof mount>,
  label: string,
  position: 'first' | 'last' = 'first',
) {
  const buttons = wrapper.findAll('button').filter((button) => button.text() === label)
  const button = position === 'last' ? buttons[buttons.length - 1] : buttons[0]
  expect(button).toBeTruthy()
  await button.trigger('click')
}

function elementStubs() {
  return {
    ElButton: {
      props: ['loading'],
      template: '<button type="button" :disabled="loading" @click="$emit(\'click\')"><slot /></button>',
    },
    ElButtonGroup: { template: '<div><slot /></div>' },
    ElForm: { template: '<form @submit.prevent><slot /></form>' },
    ElFormItem: {
      props: ['label'],
      template: '<label><span>{{ label }}</span><slot /></label>',
    },
    ElIcon: { template: '<span><slot /></span>' },
    ElInput: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
    },
  }
}
