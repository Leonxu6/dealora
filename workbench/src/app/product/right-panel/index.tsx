import { useStore } from '@nanostores/react'
import type { FC } from 'react'

import { TextTab, TextTabMeta } from '@/components/ui/text-tab'

import { useBoard } from '../api'
import { $rightTab, type RightTab } from '../detail/store'
import { useProductText } from '../messages'

import { CustomersTab } from './customers-tab'
import { Decisions } from './decisions'
import { EmailsTab } from './emails-tab'
import { LogTab } from './log-tab'
import { TasksTab } from './tasks-tab'

const TABS: RightTab[] = ['tasks', 'customers', 'emails', 'log']

const BODIES: Record<RightTab, FC> = {
  tasks: TasksTab,
  customers: CustomersTab,
  emails: EmailsTab,
  log: LogTab
}

/** Her work, beside the conversation: what waits for the boss on top, then the lists. */
export function RightPanel() {
  const text = useProductText()
  const tab = useStore($rightTab)
  const { data: board } = useBoard()
  const Body = BODIES[tab]

  return (
    <aside className="flex w-[22rem] shrink-0 flex-col border-l border-(--ui-stroke-tertiary) bg-(--ui-sidebar-surface-background)">
      <Decisions />
      <div className="flex h-9 shrink-0 items-center gap-3 px-3">
        {TABS.map(id => (
          <TextTab active={tab === id} key={id} onClick={() => $rightTab.set(id)}>
            {text.tabs[id]}
            {id === 'tasks' && board && board.running.length > 0 ? <TextTabMeta>{board.running.length}</TextTabMeta> : null}
            {id === 'emails' && board && board.unhandled_emails > 0 ? (
              <TextTabMeta>{board.unhandled_emails}</TextTabMeta>
            ) : null}
          </TextTab>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <Body />
      </div>
    </aside>
  )
}
