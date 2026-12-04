// The boss talks to the employee in her one conversation. The workbench plugin
// opens it when it exists. Before it exists (a new employee, or her old
// conversation was archived) nothing would be on screen, and a message typed
// then would start a conversation with nobody. So the shell creates hers once,
// the way a click on a bot does: titled, hidden from session lists, and
// without an opening turn: the boss speaks first.

import { host } from '@hermes/plugin-sdk'

import { CANONICAL_CHAT_TITLE, openBotCanonicalChat } from '@/plugins/hermes-bots/canonical-chat'

import { EMPLOYEE_PROFILE, employeeRoute } from './api'

let started = false

export async function ensureEmployeeChat(): Promise<void> {
  if (started) {
    return
  }

  started = true

  for (let attempt = 0; attempt < 30; attempt++) {
    try {
      const res = await host.requestProfile<{ sessions?: unknown[] }>(await employeeRoute(), 'session.list', {
        title: CANONICAL_CHAT_TITLE,
        include_hidden: true,
        limit: 1
      })

      if (!res.sessions?.length) {
        await openBotCanonicalChat(EMPLOYEE_PROFILE)
      }

      return
    } catch {
      // The gateway socket is still connecting: try again shortly.
      await new Promise(resolve => window.setTimeout(resolve, 1500))
    }
  }
}
