import { describe, expect, it } from 'vitest'

import { routes } from './index'

describe('application routes', () => {
  it('covers the consolidated creation page structure', () => {
    const paths = routes.map((route) => route.path)

    expect(paths).toEqual(
      expect.arrayContaining([
        '/',
        '/login',
        '/articles',
        '/workspace',
        '/workspace/runs/:runId',
        '/workspace/articles/:articleId',
        '/workspace/:runId',
        '/editor/:articleId?',
        '/billing',
        '/billing/orders',
        '/settings',
        '/admin',
      ]),
    )

    const legacyRoute = routes.find((route) => route.path === '/articles/new')
    expect(legacyRoute?.component).toBeUndefined()
  })

  it('keeps the old new-creation URL as a workspace redirect for compatibility', () => {
    const legacyRedirect = routes.find((route) => route.path === '/articles/new')

    expect(legacyRedirect?.redirect).toBe('/workspace')
  })

  it('marks home and workspace routes as authenticated and admin routes as admin-only', () => {
    const byPath = new Map(routes.map((route) => [route.path, route]))

    expect(byPath.get('/')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/articles')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/workspace')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/workspace/runs/:runId')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/workspace/articles/:articleId')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/billing/orders')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/settings')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/admin')?.meta).toMatchObject({
      requiresAuth: true,
      requiresAdmin: true,
    })
  })
})
