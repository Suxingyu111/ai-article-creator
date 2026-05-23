import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AppShell from './AppShell.vue'
import { useAuthStore } from '../stores/auth'

const push = vi.fn()
const mountedWrappers: Array<{ unmount: () => void }> = []

vi.mock('vue-router', () => ({
  useRoute: () => ({ path: '/editor/article_123' }),
  useRouter: () => ({ push }),
}))

describe('AppShell top navigation', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
    setActivePinia(createPinia())
    push.mockReset()

    const auth = useAuthStore()
    auth.$patch({
      authenticated: true,
      user: {
        id: 'user_123',
        email: 'creator@example.com',
        display_name: '内容主理人',
        role: 'user',
        status: 'active',
        avatar_url: null,
        locale: 'zh-CN',
        timezone: 'Asia/Shanghai',
        created_at: '2026-05-22T00:00:00Z',
        last_login_at: '2026-05-22T01:00:00Z',
      },
      subscription: {
        plan: 'premium',
        status: 'active',
        billing_cycle: 'monthly',
        current_period_start: '2026-05-01T00:00:00Z',
        current_period_end: '2026-06-01T00:00:00Z',
      },
      membership: {
        tier: 'vip',
        plan: 'vip',
        billing_cycle: 'monthly',
        status: 'active',
        unlimited_usage: false,
        current_period_end: '2026-06-01T00:00:00Z',
        source: 'stripe',
        entitlements: ['premium_export'],
        allowed_providers: ['pexels'],
        quotas: {},
      },
    })
  })

  afterEach(() => {
    mountedWrappers.splice(0).forEach((wrapper) => wrapper.unmount())
    document.body.innerHTML = ''
  })

  it('renders primary navigation in the top bar instead of a sidebar', () => {
    const wrapper = mountShell()

    expect(wrapper.find('[data-test="app-topnav"]').exists()).toBe(true)
    expect(wrapper.find('aside.sidebar').exists()).toBe(false)
    expect(wrapper.find('[data-test="topnav-link-workspace"]').text()).toContain('创作')
    expect(wrapper.find('[data-test="topnav-link-workspace"]').text()).not.toContain('创作工作台')
    expect(wrapper.find('[data-test="topnav-link-editor"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="topnav-link-orders"]').exists()).toBe(false)
    expect(wrapper.find('.topnav-list').text()).not.toContain('文章编辑')
    expect(wrapper.find('.topnav-list').text()).not.toContain('历史订单')
    expect(wrapper.find('.workspace-heading').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('个人工作区')
    expect(wrapper.text()).not.toContain('AI 图文创作平台')
  })

  it('removes stale workspace headings left by old shell markup', async () => {
    const staleHeading = document.createElement('header')
    staleHeading.className = 'workspace-heading'
    staleHeading.textContent = '个人工作区 AI 图文创作平台'
    document.body.appendChild(staleHeading)

    mountShell({ attachTo: document.body })

    expect(document.body.querySelector('.workspace-heading')).toBeNull()
    expect(document.body.textContent).not.toContain('个人工作区')
    expect(document.body.textContent).not.toContain('AI 图文创作平台')

    const lateHeading = document.createElement('header')
    lateHeading.className = 'workspace-heading'
    lateHeading.textContent = '个人工作区 AI 图文创作平台'
    document.body.appendChild(lateHeading)

    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(document.body.querySelector('.workspace-heading')).toBeNull()
    expect(document.body.textContent).not.toContain('个人工作区')
    expect(document.body.textContent).not.toContain('AI 图文创作平台')
  })

  it('shows an avatar-only trigger and keeps membership details in the profile menu', () => {
    const wrapper = mountShell()

    const trigger = wrapper.find('.profile-trigger')
    expect(trigger.text()).toBe('内')

    const avatar = wrapper.find('[data-test="profile-avatar"]')
    expect(avatar.text()).toBe('内')
    expect(trigger.find('[data-test="membership-badge"]').exists()).toBe(false)

    const popover = wrapper.find('[data-test="profile-popover"]')
    expect(popover.text()).toContain('内容主理人')
    expect(popover.text()).toContain('creator@example.com')
    expect(popover.text()).toContain('PREMIUM')
    expect(popover.text()).toContain('会员中心')
    expect(popover.text()).toContain('账户设置')
    expect(popover.text()).toContain('退出登录')
  })
})

function mountShell(options: Parameters<typeof mount>[1] = {}) {
  const wrapper = mount(AppShell, {
    slots: {
      default: '<div>页面内容</div>',
    },
    global: {
      stubs: {
        RouterLink: {
          props: ['to'],
          template: '<a :href="typeof to === \'string\' ? to : to.path"><slot /></a>',
        },
        ElIcon: {
          template: '<span><slot /></span>',
        },
      },
    },
    ...options,
  })
  mountedWrappers.push(wrapper)
  return wrapper
}
