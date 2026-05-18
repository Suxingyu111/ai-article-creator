import { requestJson, setCsrfToken } from './http'
import type {
  AuthSessionResponse,
  ChangePasswordRequest,
  LoginRequest,
  RegisterRequest,
  SessionInfo,
  UpdateMeRequest,
  UserSummary,
} from '../types/auth'

function rememberCsrf(payload: AuthSessionResponse) {
  if (payload.csrf_token) {
    setCsrfToken(payload.csrf_token)
    return payload
  }
  const cookieToken = readCookie('aiac_csrf')
  if (cookieToken) {
    setCsrfToken(cookieToken)
  }
  return payload
}

export async function register(payload: RegisterRequest) {
  const response = await requestJson<AuthSessionResponse>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return rememberCsrf(response)
}

export async function login(payload: LoginRequest) {
  const response = await requestJson<AuthSessionResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return rememberCsrf(response)
}

export async function logout() {
  const response = await requestJson<{ message: string }>('/api/auth/logout', {
    method: 'POST',
  })
  setCsrfToken(null)
  return response
}

export async function loadSession() {
  const response = await requestJson<AuthSessionResponse>('/api/auth/session')
  return rememberCsrf(response)
}

export function updateMe(payload: UpdateMeRequest) {
  return requestJson<UserSummary>('/api/auth/me', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function changePassword(payload: ChangePasswordRequest) {
  return requestJson<{ message: string }>('/api/auth/me/change-password', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listSessions() {
  return requestJson<SessionInfo[]>('/api/auth/me/sessions')
}

export function revokeSession(sessionId: string) {
  return requestJson<{ message: string }>(`/api/auth/me/sessions/${sessionId}`, {
    method: 'DELETE',
  })
}

function readCookie(name: string) {
  if (typeof document === 'undefined') return null
  const match = document.cookie
    .split('; ')
    .find((item) => item.startsWith(`${encodeURIComponent(name)}=`))
  return match ? decodeURIComponent(match.split('=')[1] ?? '') : null
}
