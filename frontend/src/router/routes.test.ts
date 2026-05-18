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
        '/settings',
        '/admin',
      ]),
    )
  })
})
