let workspaceHeadingObserver: MutationObserver | null = null
let cleanupConsumers = 0

export function removeWorkspaceHeadings() {
  document.querySelectorAll('.workspace-heading').forEach((node) => node.remove())
}

export function startWorkspaceHeadingCleanup() {
  cleanupConsumers += 1
  removeWorkspaceHeadings()

  if (workspaceHeadingObserver || typeof MutationObserver === 'undefined') return

  workspaceHeadingObserver = new MutationObserver(() => {
    removeWorkspaceHeadings()
  })
  workspaceHeadingObserver.observe(document.body, { childList: true, subtree: true })
}

export function stopWorkspaceHeadingCleanup() {
  cleanupConsumers = Math.max(0, cleanupConsumers - 1)

  if (cleanupConsumers > 0) return

  workspaceHeadingObserver?.disconnect()
  workspaceHeadingObserver = null
}
