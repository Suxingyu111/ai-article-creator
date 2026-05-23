<script setup lang="ts">
import {
  Collection,
  CreditCard,
  DataAnalysis,
  Grid,
  House,
  Lock,
  SwitchButton,
  Setting,
} from '@element-plus/icons-vue'
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '../stores/auth'
import { startWorkspaceHeadingCleanup, stopWorkspaceHeadingCleanup } from '../utils/removeWorkspaceHeadings'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const navItems = [
  { key: 'home', label: '首页', path: '/', icon: House },
  { key: 'workspace', label: '创作', path: '/workspace', icon: Grid },
  { key: 'articles', label: '文章库', path: '/articles', icon: Collection },
  { key: 'billing', label: '会员中心', path: '/billing', icon: CreditCard },
  { key: 'admin', label: '管理后台', path: '/admin', icon: DataAnalysis, adminOnly: true },
  { key: 'settings', label: '账户设置', path: '/settings', icon: Setting },
]

const visibleNavItems = computed(() => navItems.filter((item) => !item.adminOnly || auth.isAdmin))

const activePath = computed(() => {
  if (route.path === '/') return '/'
  if (route.path.startsWith('/workspace')) return '/workspace'
  if (route.path.startsWith('/billing')) return '/billing'
  return route.path
})

const avatarText = computed(() => {
  const source = auth.user?.display_name?.trim() || auth.user?.email?.trim() || 'AC'
  return source.slice(0, 1).toUpperCase()
})

const membershipTone = computed(() => {
  if (auth.isAdmin || auth.membership?.tier === 'admin') return 'admin'
  if (auth.subscription?.plan === 'premium') return 'premium'
  if (auth.subscription?.plan === 'pro') return 'pro'
  if (auth.membership?.tier === 'vip' || auth.subscription?.plan === 'vip') return 'vip'
  return 'free'
})

const membershipLabel = computed(() => {
  const labels = {
    admin: 'ADMIN',
    premium: 'PREMIUM',
    pro: 'PRO',
    vip: 'VIP',
    free: 'FREE',
  }
  return labels[membershipTone.value]
})

const membershipDescription = computed(() => {
  const descriptions = {
    admin: '管理权限与全量运营能力',
    premium: 'Premium 创作权益已启用',
    pro: 'Pro 高阶创作权益',
    vip: 'VIP 会员权益已启用',
    free: 'Free 基础创作额度',
  }
  return descriptions[membershipTone.value]
})

const profileEmail = computed(() => auth.user?.email ?? '登录后同步创作与会员权益')

onMounted(() => {
  startWorkspaceHeadingCleanup()
})

onBeforeUnmount(() => {
  stopWorkspaceHeadingCleanup()
})

async function logout() {
  await auth.logout()
  ElMessage.success('已退出登录。')
  await router.push('/login')
}
</script>

<template>
  <div class="app-shell">
    <header class="app-topnav" data-test="app-topnav">
      <div class="topnav-inner">
        <RouterLink class="brand" to="/">
          <span class="brand-mark">AC</span>
          <span>
            <strong>图文创作</strong>
            <small>Creator Console</small>
          </span>
        </RouterLink>

        <nav class="topnav-list" aria-label="主导航">
          <RouterLink
            v-for="item in visibleNavItems"
            :key="item.path"
            class="topnav-link"
            :class="{ active: activePath === item.path }"
            :data-test="`topnav-link-${item.key}`"
            :to="item.path"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </RouterLink>
        </nav>

        <div class="profile-menu">
          <button class="profile-trigger" type="button" aria-haspopup="menu" aria-label="打开用户菜单">
            <span class="profile-avatar" data-test="profile-avatar">
              <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" :alt="auth.displayName" />
              <span v-else>{{ avatarText }}</span>
            </span>
          </button>

          <div class="profile-popover" data-test="profile-popover" role="menu">
            <div class="profile-card-head">
              <span class="profile-card-avatar">
                <img
                  v-if="auth.user?.avatar_url"
                  :src="auth.user.avatar_url"
                  :alt="auth.displayName"
                />
                <span v-else>{{ avatarText }}</span>
              </span>
              <span>
                <strong>{{ auth.displayName }}</strong>
                <small>{{ profileEmail }}</small>
              </span>
            </div>

            <div class="profile-plan" :class="`tone-${membershipTone}`">
              <span>{{ membershipLabel }}</span>
              <small>{{ membershipDescription }}</small>
            </div>

            <div class="profile-menu-actions">
              <RouterLink class="profile-menu-item" to="/billing" role="menuitem">
                <el-icon><CreditCard /></el-icon>
                <span>会员中心</span>
              </RouterLink>
              <RouterLink class="profile-menu-item" to="/settings" role="menuitem">
                <el-icon><Setting /></el-icon>
                <span>账户设置</span>
              </RouterLink>
              <RouterLink class="profile-menu-item" to="/settings" role="menuitem">
                <el-icon><Lock /></el-icon>
                <span>安全设置</span>
              </RouterLink>
              <button class="profile-menu-item danger" type="button" role="menuitem" @click="logout">
                <el-icon><SwitchButton /></el-icon>
                <span>退出登录</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </header>

    <main class="main-panel">
      <section class="content-surface">
        <slot />
      </section>
    </main>
  </div>
</template>
