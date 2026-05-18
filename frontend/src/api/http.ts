const rawBaseUrl = import.meta.env.VITE_API_BASE_URL ?? ''
const apiBaseUrl = rawBaseUrl.replace(/\/$/, '')
let csrfToken: string | null = null

export class ApiError extends Error {
  readonly code: string
  readonly detail: string
  readonly status: number
  readonly payload: unknown

  constructor(params: { code: string; detail: string; status: number; payload?: unknown }) {
    super(params.detail)
    this.name = 'ApiError'
    this.code = params.code
    this.detail = params.detail
    this.status = params.status
    this.payload = params.payload
  }
}

export function apiUrl(path: string) {
  return `${apiBaseUrl}${path.startsWith('/') ? path : `/${path}`}`
}

export function setCsrfToken(token: string | null) {
  csrfToken = token
}

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)

  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const method = (init.method ?? 'GET').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken && !headers.has('X-CSRF-Token')) {
    headers.set('X-CSRF-Token', csrfToken)
  }

  const response = await fetch(apiUrl(path), {
    ...init,
    headers,
    credentials: 'include',
  })

  const payload = await parseResponse(response)

  if (!response.ok) {
    const errorPayload = asErrorPayload(payload)
    throw new ApiError({
      code: errorPayload.code,
      detail: errorPayload.detail,
      status: response.status,
      payload,
    })
  }

  return payload as T
}

async function parseResponse(response: Response) {
  const text = await response.text()
  if (!text) {
    return null
  }

  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

function asErrorPayload(payload: unknown) {
  if (payload && typeof payload === 'object') {
    const maybePayload = payload as { code?: unknown; detail?: unknown }
    return {
      code: typeof maybePayload.code === 'string' ? maybePayload.code : 'request_failed',
      detail: typeof maybePayload.detail === 'string' ? maybePayload.detail : '请求失败，请稍后重试。',
    }
  }

  return {
    code: 'request_failed',
    detail: '请求失败，请稍后重试。',
  }
}
