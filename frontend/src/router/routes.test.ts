import { describe, expect, it } from 'vitest'

import { routes } from './index'

describe('application routes', () => {
  it('covers the first-version page structure from the design document', () => {
    const paths = routes.map((route) => route.path)

    expect(paths).toEqual(
      expect.arrayContaining([
        '/login',
        '/articles',
        '/articles/new',
        '/workspace/:runId?',
        '/editor/:articleId?',
        '/billing',
        '/billing/orders',
        '/settings',
        '/admin',
      ]),
    )
  })

  it('marks workspace routes as authenticated and admin routes as admin-only', () => {
    const byPath = new Map(routes.map((route) => [route.path, route]))

    expect(byPath.get('/articles')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/articles/new')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/billing/orders')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/settings')?.meta?.requiresAuth).toBe(true)
    expect(byPath.get('/admin')?.meta).toMatchObject({
      requiresAuth: true,
      requiresAdmin: true,
    })
  })
})
