import { useStore } from '@nanostores/react'

import { StatusDot } from '@/components/status-dot'
import { RowButton } from '@/components/ui/row-button'
import { cn } from '@/lib/utils'

import { useBoard } from './api'
import { $rightTab, closeDetail, type RightTab } from './detail/store'
import { employeeStatus, statusLine } from './labels'
import { useProductText } from './messages'

/** The line above the conversation: what she is doing right now, and today's numbers. */
export function TopLine() {
  const text = useProductText()
  const { data: board, isError } = useBoard()
  const activeTab = useStore($rightTab)
  const status = employeeStatus(board, isError)
  const today = board?.today

  const numbers: { label: string; tab: RightTab; value: number }[] = today
    ? [
        { label: text.top.found, value: today.companies_found, tab: 'customers' },
        { label: text.top.researched, value: today.researched, tab: 'customers' },
        { label: text.top.emailed, value: today.emails_first + today.emails_follow_up, tab: 'emails' },
        { label: text.top.replies, value: today.replies, tab: 'emails' },
        { label: text.top.demos, value: today.demos, tab: 'customers' }
      ]
    : []

  return (
    <header className="flex h-10 shrink-0 items-center gap-4 border-b border-(--ui-stroke-tertiary) px-4 text-[0.8125rem]">
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <StatusDot tone={status === 'working' ? 'good' : status === 'offline' ? 'bad' : 'muted'} />
        <span
          className={cn('min-w-0 truncate', status === 'offline' ? 'text-(--ui-text-secondary)' : 'text-(--ui-text-primary)')}
        >
          {statusLine(text, board, isError)}
        </span>
        {status === 'offline' && <span className="shrink-0 text-xs text-(--ui-text-quaternary)">{text.top.offlineHint}</span>}
      </div>
      {numbers.length > 0 && (
        <div className="flex shrink-0 items-center gap-1 text-xs text-(--ui-text-tertiary)">
          <span className="pr-1 text-(--ui-text-quaternary)">{text.top.today}</span>
          {numbers.map(item => (
            <RowButton
              aria-pressed={activeTab === item.tab}
              className="flex items-baseline gap-1 rounded-md px-1.5 py-0.5 transition-colors hover:bg-(--chrome-action-hover) hover:text-(--ui-text-primary) hover:transition-none"
              key={item.label}
              onClick={() => {
                closeDetail()
                $rightTab.set(item.tab)
              }}
            >
              <span>{item.label}</span>
              <span className={cn('tabular-nums', item.value > 0 ? 'text-(--ui-text-primary)' : 'text-(--ui-text-quaternary)')}>
                {item.value}
              </span>
            </RowButton>
          ))}
        </div>
      )}
    </header>
  )
}
