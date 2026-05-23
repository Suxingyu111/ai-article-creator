import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { useAuthStore } from '../stores/auth'

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'home',
    component: () => import('../views/HomeView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/AuthView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/articles',
    name: 'articles',
    component: () => import('../views/ArticleLibraryView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/articles/new',
    redirect: '/workspace',
  },
  {
    path: '/workspace',
    name: 'workspace',
    component: () => import('../views/WorkspaceView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/workspace/runs/:runId',
    name: 'workspace-run',
    component: () => import('../views/WorkspaceView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/workspace/articles/:articleId',
    name: 'workspace-article',
    component: () => import('../views/WorkspaceView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/workspace/:runId',
    redirect: (to) => `/workspace/runs/${String(to.params.runId)}`,
  },
  {
    path: '/editor/:articleId?',
    name: 'editor',
    redirect: (to) => {
      const articleId = to.params.articleId
      return typeof articleId === 'string' && articleId
        ? `/workspace/articles/${articleId}`
        : '/articles'
    },
    meta: { requiresAuth: true },
  },
  {
    path: '/billing',
    name: 'billing',
    component: () => import('../views/BillingView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/billing/orders',
    name: 'billing-orders',
    component: () => import('../views/BillingOrdersView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../views/SettingsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/admin',
    name: 'admin',
    component: () => import('../views/AdminView.vue'),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  await auth.initialize()

  if (to.meta.requiresAuth && !auth.authenticated) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (to.meta.requiresAdmin && !auth.isAdmin) {
    return '/articles'
  }

  if (to.meta.guestOnly && auth.authenticated) {
    return '/'
  }

  return true
})
