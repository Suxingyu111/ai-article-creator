import { afterEach, describe, expect, it, vi } from 'vitest'

import { login, register } from './auth'
import { normalizeApiBaseUrl, requestJson, setCsrfToken } from './http'

describe('auth API client', () => {
  afterEach(() => {
    setCsrfToken(null)
    vi.unstubAllGlobals()
  })

  it('registers a user with browser credentials included', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          authenticated: true,
          csrf_token: 'csrf_123',
          user: {
            id: 'user_123',
            email: 'creator@example.com',
            role: 'user',
            status: 'active',
            display_name: '内容创作者',
            created_at: '2026-05-19T00:00:00Z',
          },
          subscription: { plan: 'free', status: 'active' },
          entitlements: ['basic_export'],
          quotas: {},
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    await register({
      email: 'creator@example.com',
      password: 'correct-horse-battery-staple',
      display_name: '内容创作者',
    })

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/auth/register'),
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
      }),
    )
  })

  it('attaches csrf token to mutating requests after login', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ authenticated: true, csrf_token: 'csrf_abc' }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        )
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ message: 'ok' }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        ),
    )

    await login({ email: 'creator@example.com', password: 'correct-horse-battery-staple' })
    await requestJson('/api/example', { method: 'POST', body: JSON.stringify({ ok: true }) })

    expect(fetch).toHaveBeenLastCalledWith(
      expect.stringContaining('/api/example'),
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    )
    const headers = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[1][1].headers as Headers
    expect(headers.get('X-CSRF-Token')).toBe('csrf_abc')
  })

  it('normalizes loopback API host to the page host for cookie-based sessions', () => {
    expect(normalizeApiBaseUrl('http://127.0.0.1:8001', 'localhost', true)).toBe('')
    expect(normalizeApiBaseUrl('http://localhost:8001', '127.0.0.1', true)).toBe('')
    expect(normalizeApiBaseUrl('http://127.0.0.1:8001', 'localhost')).toBe(
      'http://localhost:8001',
    )
    expect(normalizeApiBaseUrl('http://localhost:8001', '127.0.0.1')).toBe(
      'http://127.0.0.1:8001',
    )
    expect(normalizeApiBaseUrl('https://api.example.com', 'localhost')).toBe(
      'https://api.example.com',
    )
  })
})
