import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import HomeView from './HomeView.vue'

const push = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

vi.mock('../layouts/AppShell.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

describe('HomeView', () => {
  it('sends the topic to the workspace when the user starts writing', async () => {
    push.mockReset()
    const wrapper = mount(HomeView, {
      global: {
        stubs: elementStubs(),
      },
    })

    await wrapper.find('[data-test="home-topic-input"]').setValue('AI 如何改变个人知识管理')
    await wrapper.find('[data-test="home-start-button"]').trigger('click')

    expect(push).toHaveBeenCalledWith({
      path: '/workspace',
      query: { topic: 'AI 如何改变个人知识管理' },
    })
  })

  it('does not render the workspace preview card', () => {
    const wrapper = mount(HomeView, {
      global: {
        stubs: elementStubs(),
      },
    })

    expect(wrapper.find('.home-studio-preview').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('一次可交付的文章')
    expect(wrapper.text()).not.toContain('Final Draft')
  })

  it('uses concise publishing-focused hero copy without the editorial process motif', () => {
    const wrapper = mount(HomeView, {
      global: {
        stubs: elementStubs(),
      },
    })

    expect(wrapper.text()).toContain('输入一个选题，生成可发布的图文稿')
    expect(wrapper.text()).toContain('从灵感到交付，只保留你真正需要确认的节点')
    expect(wrapper.find('.home-process-mark').exists()).toBe(false)
    expect(wrapper.find('[aria-label="选题到成稿流程图"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('进入完整图文创作工作台')
  })
})

function elementStubs() {
  return {
    ElButton: {
      props: ['disabled'],
      template: '<button type="button" :disabled="disabled"><slot /></button>',
    },
    ElInput: {
      props: ['modelValue'],
      emits: ['update:modelValue', 'keyup'],
      template:
        '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" @keyup.enter="$emit(\'keyup\', $event)" />',
    },
  }
}
