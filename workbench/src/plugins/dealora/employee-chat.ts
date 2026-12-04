import { host } from '@hermes/plugin-sdk'

import { EMPLOYEE_PROFILE, employeeRoute } from './api'

interface SessionRow {
  id: string
  resolved_id?: null | string
}

/** Open the employee's own conversation: its canonical Bot Chat, found by
 *  title every time (a compressed conversation resolves to its live tip). */
export async function openEmployeeChat(): Promise<void> {
  for (let attempt = 0; attempt < 30; attempt++) {
    try {
      const route = await employeeRoute()

      const res = await host.requestProfile<{ sessions?: SessionRow[] }>(route, 'session.list', {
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
          // Opening by name keeps a local gateway's open as it was; the app's
          // remote gateway is reached only by its route.
          ...(typeof route !== 'string' && route.mode === 'remote' ? { route } : {}),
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
