<script setup lang="ts">
import {
  Collection,
  CreditCard,
  DataAnalysis,
  EditPen,
  Grid,
  Lock,
  SwitchButton,
  Plus,
  Setting,
  Tickets,
  User,
} from '@element-plus/icons-vue'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const navItems = [
  { label: '文章库', path: '/articles', icon: Collection },
  { label: '新建创作', path: '/articles/new', icon: Plus },
  { label: '创作工作台', path: '/workspace', icon: Grid },
  { label: '文章编辑', path: '/editor', icon: EditPen },
  { label: '会员中心', path: '/billing', icon: CreditCard },
  { label: '历史订单', path: '/billing/orders', icon: Tickets },
  { label: '管理后台', path: '/admin', icon: DataAnalysis, adminOnly: true },
  { label: '账户设置', path: '/settings', icon: Setting },
]

const visibleNavItems = computed(() => navItems.filter((item) => !item.adminOnly || auth.isAdmin))

const activePath = computed(() => {
  if (route.path.startsWith('/workspace')) return '/workspace'
  if (route.path.startsWith('/editor')) return '/editor'
  if (route.path.startsWith('/billing/orders')) return '/billing/orders'
  return route.path
})

async function logout() {
  await auth.logout()
  ElMessage.success('已退出登录。')
  await router.push('/login')
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <RouterLink class="brand" to="/articles">
        <span class="brand-mark">AC</span>
        <span>
          <strong>图文创作</strong>
          <small>Creator Console</small>
        </span>
      </RouterLink>

      <nav class="nav-list" aria-label="主导航">
        <RouterLink
          v-for="item in visibleNavItems"
          :key="item.path"
          class="nav-item"
          :class="{ active: activePath === item.path }"
          :to="item.path"
        >
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>
    </aside>

    <main class="main-panel">
      <header class="topbar">
        <div>
          <p class="eyebrow">个人工作区</p>
          <h1>AI 图文创作平台</h1>
        </div>
        <div class="topbar-actions">
          <el-tag type="success" effect="plain">{{ auth.planLabel }}</el-tag>
          <el-button :icon="User">{{ auth.displayName }}</el-button>
          <el-button :icon="Lock" @click="$router.push('/settings')">安全</el-button>
          <el-button :icon="SwitchButton" circle aria-label="退出登录" @click="logout" />
        </div>
      </header>

      <section class="content-surface">
        <slot />
      </section>
    </main>
  </div>
</template>
