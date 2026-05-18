import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    redirect: '/articles',
  },
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/AuthView.vue'),
  },
  {
    path: '/articles',
    name: 'articles',
    component: () => import('../views/ArticleLibraryView.vue'),
  },
  {
    path: '/articles/new',
    name: 'new-creation',
    component: () => import('../views/NewCreationView.vue'),
  },
  {
    path: '/workspace/:runId?',
    name: 'workspace',
    component: () => import('../views/WorkspaceView.vue'),
  },
  {
    path: '/editor/:articleId?',
    name: 'editor',
    component: () => import('../views/EditorView.vue'),
  },
  {
    path: '/billing',
    name: 'billing',
    component: () => import('../views/BillingView.vue'),
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../views/SettingsView.vue'),
  },
  {
    path: '/admin',
    name: 'admin',
    component: () => import('../views/AdminView.vue'),
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})
