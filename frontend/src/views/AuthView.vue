<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Collection, CreditCard, Key, Lock, MagicStick, Plus, User } from '@element-plus/icons-vue'

import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const mode = ref<'login' | 'register'>('login')

const loginForm = reactive({
  email: '',
  password: '',
})

const registerForm = reactive({
  email: '',
  password: '',
  display_name: '',
})

const trustItems = [
  {
    icon: MagicStick,
    title: '创作流程',
    description: '选题、标题、大纲、正文和配图进度会跟随账号保存。',
  },
  {
    icon: CreditCard,
    title: '会员权益',
    description: '登录后自动同步额度、可用图片来源和高级创作能力。',
  },
  {
    icon: Collection,
    title: '文章资产',
    description: '文章库、编辑版本和素材包会按账号隔离管理。',
  },
]

async function submitLogin() {
  try {
    await auth.login(loginForm)
    ElMessage.success('登录成功。')
    await router.push('/')
  } catch {
    ElMessage.error(auth.error ?? '登录失败。')
  }
}

async function submitRegister() {
  try {
    await auth.register(registerForm)
    ElMessage.success('注册成功。')
    await router.push('/')
  } catch {
    ElMessage.error(auth.error ?? '注册失败。')
  }
}
</script>

<template>
  <AppShell>
    <div class="auth-layout">
      <section class="auth-copy">
        <div class="auth-brand-row" aria-hidden="true">
          <span class="brand-mark">AC</span>
          <span>
            <strong>图文创作</strong>
            <small>Creator Console</small>
          </span>
        </div>
        <p class="eyebrow">Account Access</p>
        <h1>回到你的创作工作区</h1>
        <p>
          登录后继续管理选题、生成进度、文章版本和会员权益。所有内容都会按账号同步，
          让创作链路保持干净可追踪。
        </p>

        <div class="auth-highlights" aria-label="登录后可同步的能力">
          <article v-for="item in trustItems" :key="item.title" class="auth-highlight">
            <span class="auth-highlight__icon">
              <el-icon><component :is="item.icon" /></el-icon>
            </span>
            <span>
              <strong>{{ item.title }}</strong>
              <small>{{ item.description }}</small>
            </span>
          </article>
        </div>
      </section>

      <section class="auth-form" aria-labelledby="auth-form-title">
        <div class="auth-form__header">
          <span class="auth-form__icon">
            <el-icon><User /></el-icon>
          </span>
          <span>
            <p class="eyebrow">Secure Session</p>
            <h2 id="auth-form-title">{{ mode === 'login' ? '登录账号' : '创建账号' }}</h2>
          </span>
        </div>

        <div class="segmented" role="tablist" aria-label="账号操作">
          <el-button :type="mode === 'login' ? 'primary' : 'default'" @click="mode = 'login'">
            登录
          </el-button>
          <el-button :type="mode === 'register' ? 'primary' : 'default'" @click="mode = 'register'">
            注册
          </el-button>
        </div>

        <el-form v-if="mode === 'login'" label-position="top" @submit.prevent="submitLogin">
          <p class="auth-helper">使用邮箱继续，系统会同步你的会员状态、创作配额和最近任务。</p>
          <el-form-item label="邮箱">
            <el-input v-model="loginForm.email" autocomplete="email" placeholder="you@example.com" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="loginForm.password"
              type="password"
              show-password
              autocomplete="current-password"
              placeholder="输入登录密码"
            />
          </el-form-item>
          <el-button
            type="primary"
            class="full-width"
            :icon="Key"
            :loading="auth.loading"
            @click="submitLogin"
          >
            登录
          </el-button>
        </el-form>

        <el-form v-else label-position="top" @submit.prevent="submitRegister">
          <p class="auth-helper">创建账号后会直接进入首页，随后可以从“创作”开始新的图文任务。</p>
          <el-form-item label="显示名称">
            <el-input v-model="registerForm.display_name" autocomplete="name" placeholder="例如：内容创作者" />
          </el-form-item>
          <el-form-item label="邮箱">
            <el-input v-model="registerForm.email" autocomplete="email" placeholder="you@example.com" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="registerForm.password"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="设置登录密码"
            />
          </el-form-item>
          <el-button
            type="primary"
            class="full-width"
            :icon="Plus"
            :loading="auth.loading"
            @click="submitRegister"
          >
            创建账号
          </el-button>
        </el-form>

        <div class="auth-note">
          <el-icon><Lock /></el-icon>
          <span>本地开发中，管理员测试账号请使用 admin@example.com 注册。</span>
        </div>
      </section>
    </div>
  </AppShell>
</template>
