import './conversation/register'

import { useEffect } from 'react'

import { OPEN_JOB_EVENT } from '@/plugins/dealora/api'

import { WiredPane } from '../contrib/wiring'

import { declineApprovals } from './decline-approvals'
import { DetailPanel } from './detail/detail-panel'
import { openDetail } from './detail/store'
import { EmployeeColumn } from './employee-column'
import { useLanguageFromSettings } from './language-sync'
import { trackVisits } from './last-visit'
import { ensureEmployeeChat } from './open-employee-chat'
import { RightPanel } from './right-panel'
import { useStayInConversation } from './stay-in-conversation'
import { TopLine } from './top-line'

/**
 * The Dealora product shell: the employee on the left, one conversation with
 * her in the middle, her work on the right. Same app as the stock shell — the
 * wiring above this component is identical — with the developer chrome
 * (sessions, terminal, files, layout, status bar) never mounted. See
 * docs/design-notes/workbench-redesign-plan.md in the Dealora repository for
 * what belongs here.
 */
export function ProductShell() {
  // Stylesheet hook, mirroring `data-hud-window`: product-only rules key off it.
  useEffect(() => {
    document.documentElement.setAttribute('data-product-shell', '')

    return () => document.documentElement.removeAttribute('data-product-shell')
  }, [])

  useEffect(() => {
    void ensureEmployeeChat()
  }, [])

  useEffect(() => declineApprovals(), [])
  useEffect(() => trackVisits(), [])
  useLanguageFromSettings()
  useStayInConversation()

  // A job card in the conversation asks for its job by event (plugins cannot import the shell).
  useEffect(() => {
    const onOpenJob = (event: Event) => {
      const id = (event as CustomEvent<{ id?: unknown }>).detail?.id

      if (typeof id === 'string' && id) {
        openDetail({ kind: 'job', id })
      }
    }

    window.addEventListener(OPEN_JOB_EVENT, onOpenJob)

    return () => window.removeEventListener(OPEN_JOB_EVENT, onOpenJob)
  }, [])

  return (
    <div
      className="flex h-screen w-screen min-h-0 overflow-hidden bg-(--ui-bg-chrome) text-(--ui-text-primary)"
      data-product-shell
    >
      <EmployeeColumn />
      <div className="relative flex min-h-0 min-w-0 flex-1">
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <TopLine />
          <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
            <WiredPane part="chatRoutes" />
          </div>
        </main>
        <RightPanel />
        <DetailPanel />
      </div>
    </div>
  )
}
