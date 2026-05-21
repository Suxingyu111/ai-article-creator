import { defineStore } from 'pinia'

import { loadMembership } from '../api/billing'
import {
  changePassword,
  listSessions,
  loadSession,
  login,
  logout,
  register,
  updateMe,
} from '../api/auth'
import type {
  AuthSessionResponse,
  ChangePasswordRequest,
  LoginRequest,
  MembershipSnapshot,
  RegisterRequest,
  SessionInfo,
  UpdateMeRequest,
} from '../types/auth'

interface AuthState extends AuthSessionResponse {
  initialized: boolean
  loading: boolean
  error: string | null
  sessions: SessionInfo[]
  membership: MembershipSnapshot | null
}

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    initialized: false,
    loading: false,
    error: null,
    authenticated: false,
    user: null,
    subscription: null,
    entitlements: [],
    quotas: {},
    csrf_token: null,
    sessions: [],
    membership: null,
  }),

  getters: {
    isAdmin: (state) => state.user?.role === 'admin',
    displayName: (state) => state.user?.display_name || state.user?.email || '未登录',
    planLabel: (state) => {
      if (state.membership?.tier === 'admin') return 'admin'
      if (state.membership?.tier === 'vip') return 'vip'
      return state.subscription?.plan ?? 'free'
    },
  },

  actions: {
    async initialize() {
      if (this.initialized) return
      await this.refreshSession()
    },

    async refreshSession() {
      this.loading = true
      this.error = null
      try {
        this.applySession(await loadSession())
        if (this.authenticated) {
          await this.refreshMembership()
        }
      } catch (error) {
        this.resetSession()
        this.error = normalizeError(error)
      } finally {
        this.initialized = true
        this.loading = false
      }
    },

    async register(payload: RegisterRequest) {
      this.loading = true
      this.error = null
      try {
        this.applySession(await register(payload))
        await this.refreshMembership()
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      } finally {
        this.loading = false
      }
    },

    async login(payload: LoginRequest) {
      this.loading = true
      this.error = null
      try {
        this.applySession(await login(payload))
        await this.refreshMembership()
      } catch (error) {
        this.error = normalizeError(error)
        throw error
      } finally {
        this.loading = false
      }
    },

    async logout() {
      try {
        await logout()
      } finally {
        this.resetSession()
      }
    },

    async updateProfile(payload: UpdateMeRequest) {
      const user = await updateMe(payload)
      this.user = user
      return user
    },

    async changePassword(payload: ChangePasswordRequest) {
      return changePassword(payload)
    },

    async loadSessions() {
      this.sessions = await listSessions()
      return this.sessions
    },

    async refreshMembership() {
      if (!this.authenticated) {
        this.membership = null
        return null
      }
      this.membership = await loadMembership()
      return this.membership
    },

    applySession(payload: AuthSessionResponse) {
      this.authenticated = payload.authenticated
      this.user = payload.user ?? null
      this.subscription = payload.subscription ?? null
      this.entitlements = payload.entitlements ?? []
      this.quotas = payload.quotas ?? {}
      this.csrf_token = payload.csrf_token ?? null
      if (!payload.authenticated) {
        this.membership = null
      }
    },

    resetSession() {
      this.authenticated = false
      this.user = null
      this.subscription = null
      this.entitlements = []
      this.quotas = {}
      this.csrf_token = null
      this.sessions = []
      this.membership = null
    },
  },
})

function normalizeError(error: unknown) {
  if (error instanceof Error) {
    return error.message
  }
  return '请求失败，请稍后重试。'
}
