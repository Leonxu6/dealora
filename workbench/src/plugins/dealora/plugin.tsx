/**
 * Dealora workbench: turns the desktop into one employee's workbench.
 *
 * - a right-hand pane: status, today's numbers, task list, prospects, mailbox, context
 * - `::task{id="t_…"}` renders a live sub-agent card inline in the conversation
 * - a status-bar summary of today's work
 * - hides nav rows the employee's boss does not need
 *
 * Data comes from the `dealora` agent plugin (plugin.dealora.* RPC) in the
 * employee's profile. No core edits.
 */

import {
  type HermesPlugin,
  host,
  PANES_AREA,
  SIDEBAR_NAV_PREFS_AREA,
  type SidebarNavPrefsContribution,
  STATUSBAR_AREAS,
  TRANSCRIPT_DIRECTIVE_AREA,
  type TranscriptDirectiveContribution
} from '@hermes/plugin-sdk'

import { EMPLOYEE_PROFILE, useOverview } from './api'
import { TaskDirective } from './task-card'
import { Workbench } from './workbench'

interface SessionRow {
  id: string
  resolved_id?: null | string
}

let openedThisLoad = false

/** The workbench has no session list: open the employee's own conversation (its
 *  canonical Bot Chat, identified by title) once per window load. */
async function openEmployeeChat(): Promise<void> {
  if (openedThisLoad) {
    return
  }

  openedThisLoad = true

  for (let attempt = 0; attempt < 30; attempt++) {
    try {
      const res = await host.requestProfile<{ sessions?: SessionRow[] }>(EMPLOYEE_PROFILE, 'session.list', {
        title: 'Bot Chat',
        include_hidden: true,
        limit: 1
      })

      const row = res.sessions?.[0]

      if (row) {
        await host.openSession(row.resolved_id || row.id, {
          awaitHydration: true,
          forceResume: true,
          intent: 'main',
          profile: EMPLOYEE_PROFILE,
          workspaceMode: 'bots'
        })
      }

      return
    } catch {
      // The gateway socket is still connecting: try again shortly.
      await new Promise(resolve => window.setTimeout(resolve, 1500))
    }
  }
}

function TodayStatus() {
  const { data } = useOverview()

  if (!data) {
    return null
  }

  const t = data.today

  return (
    <span className="inline-flex h-full items-center gap-2 px-1.5 text-[0.6875rem] tabular-nums text-(--ui-text-tertiary)">
      <span>调研 {t.researched}</span>
      <span>发信 {t.emails_first + t.emails_follow_up}</span>
      <span>回复 {t.replies}</span>
      <span>演示 {t.demos}</span>
      {data.unhandled_emails ? <span className="text-emerald-500">未处理回信 {data.unhandled_emails}</span> : null}
    </span>
  )
}

const plugin: HermesPlugin = {
  id: 'dealora',
  name: 'Dealora 工作台',
  description: '把桌面端变成一个 AI 销售员工的工作台：任务、客户、邮件、上下文，以及对话里的子任务卡片。',
  defaultEnabled: true,
  register(ctx) {
    void openEmployeeChat()

    ctx.registerMany([
      {
        id: 'workbench',
        area: PANES_AREA,
        title: '工作台',
        data: { placement: 'right', width: '360px' },
        render: () => <Workbench />
      },
      {
        id: 'today',
        area: STATUSBAR_AREAS.right,
        order: 60,
        render: () => <TodayStatus />
      },
      {
        id: 'task-directive',
        area: TRANSCRIPT_DIRECTIVE_AREA,
        data: { name: 'task', render: props => <TaskDirective {...props} /> } satisfies TranscriptDirectiveContribution
      },
      {
        id: 'nav-prefs',
        area: SIDEBAR_NAV_PREFS_AREA,
        data: { hide: ['messaging', 'artifacts', 'cron', 'new-session'] } satisfies SidebarNavPrefsContribution
      }
    ])
  }
}

export default plugin
