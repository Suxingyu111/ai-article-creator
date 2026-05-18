<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, Plus, User } from '@element-plus/icons-vue'

import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const mode = ref<'login' | 'register'>('login')

const loginForm = reactive({
  email: 'creator@example.com',
  password: 'correct-horse-battery-staple',
})

const registerForm = reactive({
  email: 'creator@example.com',
  password: 'correct-horse-battery-staple',
  display_name: '内容创作者',
})

async function submitLogin() {
  try {
    await auth.login(loginForm)
    ElMessage.success('登录成功。')
    await router.push((route.query.redirect as string) || '/articles')
  } catch {
    ElMessage.error(auth.error ?? '登录失败。')
  }
}

async function submitRegister() {
  try {
    await auth.register(registerForm)
    ElMessage.success('注册成功。')
    await router.push('/articles')
  } catch {
    ElMessage.error(auth.error ?? '注册失败。')
  }
}
</script>

<template>
  <AppShell>
    <div class="auth-layout">
      <section class="auth-copy">
        <p class="eyebrow">Account</p>
        <h2>登录你的图文创作工作区</h2>
        <p>账号会话、会员权益、创作配额和后台权限都会在登录后自动同步。</p>
      </section>

      <section class="auth-form">
        <el-button-group class="full-width segmented">
          <el-button :type="mode === 'login' ? 'primary' : 'default'" @click="mode = 'login'">
            登录
          </el-button>
          <el-button :type="mode === 'register' ? 'primary' : 'default'" @click="mode = 'register'">
            注册
          </el-button>
        </el-button-group>

        <el-form v-if="mode === 'login'" label-position="top" @submit.prevent="submitLogin">
          <el-form-item label="邮箱">
            <el-input v-model="loginForm.email" autocomplete="email" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="loginForm.password" type="password" show-password autocomplete="current-password" />
          </el-form-item>
          <el-button
            type="primary"
            class="full-width"
            :icon="User"
            :loading="auth.loading"
            @click="submitLogin"
          >
            登录
          </el-button>
        </el-form>

        <el-form v-else label-position="top" @submit.prevent="submitRegister">
          <el-form-item label="显示名称">
            <el-input v-model="registerForm.display_name" autocomplete="name" />
          </el-form-item>
          <el-form-item label="邮箱">
            <el-input v-model="registerForm.email" autocomplete="email" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="registerForm.password" type="password" show-password autocomplete="new-password" />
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
          <span>本地管理员测试账号使用 admin@example.com 注册。</span>
        </div>
      </section>
    </div>
  </AppShell>
</template>
