import { useEffect } from 'react'

import { WiredPane } from '../contrib/wiring'

/**
 * The Dealora product shell: one employee, one conversation, her work beside
 * it. Same app as the stock shell — the wiring above this component is
 * identical — with the developer chrome (sessions, terminal, files, layout,
 * status bar) never mounted. See docs/workbench-redesign-plan.md in the
 * Dealora repository for what belongs here.
 */
export function ProductShell() {
  // Stylesheet hook, mirroring `data-hud-window`: product-only rules key off it.
  useEffect(() => {
    document.documentElement.setAttribute('data-product-shell', '')

    return () => document.documentElement.removeAttribute('data-product-shell')
  }, [])

  return (
    <div
      className="flex h-screen w-screen min-h-0 flex-col overflow-hidden bg-(--ui-bg-chrome) text-(--ui-text-primary)"
      data-product-shell
    >
      <div className="flex min-h-0 flex-1">
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <WiredPane part="chatRoutes" />
        </main>
      </div>
    </div>
  )
}
