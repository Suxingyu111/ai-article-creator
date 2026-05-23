import { afterEach, describe, expect, it } from 'vitest'

import {
  startWorkspaceHeadingCleanup,
  stopWorkspaceHeadingCleanup,
} from './removeWorkspaceHeadings'

describe('workspace heading cleanup', () => {
  afterEach(() => {
    stopWorkspaceHeadingCleanup()
    stopWorkspaceHeadingCleanup()
    document.body.innerHTML = ''
  })

  it('removes stale workspace headings immediately and after later insertions', async () => {
    document.body.appendChild(createWorkspaceHeading())

    startWorkspaceHeadingCleanup()

    expect(document.body.querySelector('.workspace-heading')).toBeNull()

    document.body.appendChild(createWorkspaceHeading())
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(document.body.querySelector('.workspace-heading')).toBeNull()
  })

  it('keeps observing while one cleanup consumer is still active', async () => {
    startWorkspaceHeadingCleanup()
    startWorkspaceHeadingCleanup()
    stopWorkspaceHeadingCleanup()

    document.body.appendChild(createWorkspaceHeading())
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(document.body.querySelector('.workspace-heading')).toBeNull()
  })
})

function createWorkspaceHeading() {
  const heading = document.createElement('header')
  heading.className = 'workspace-heading'
  heading.textContent = '个人工作区 AI 图文创作平台'
  return heading
}
