import { useState } from 'react'

import { SidebarPanelLabel } from '@/app/shell/sidebar-label'
import { Button } from '@/components/ui/button'
import { RowButton } from '@/components/ui/row-button'
import { cn } from '@/lib/utils'

import { type Decision, useBoard } from '../api'
import { openDetail } from '../detail/store'
import { isPast, since, when } from '../format'
import { byUrgency } from '../labels'
import { fill, useProductText } from '../messages'
import { META_CLASS, Quiet, useNow } from '../parts'
import { draftToEmployee, sendToEmployee } from '../send-to-employee'

function DecisionItem({ decision, now }: { decision: Decision; now: Date }) {
  const text = useProductText()
  const [open, setOpen] = useState(false)
  const [picked, setPicked] = useState<null | string>(null)
  const [sent, setSent] = useState(false)
  const options = decision.options ?? []
  const overdue = isPast(decision.deadline, now)
  const more = Boolean(decision.detail || decision.default_action)

  const send = () => {
    if (picked === null) {
      return
    }

    const message = fill(text.decisions.answerWithOption, { title: decision.title, option: picked })

    if (sendToEmployee(message)) {
      setSent(true)
      setPicked(null)
    } else {
      void draftToEmployee(message)
    }
  }

  return (
    <li className="px-2 py-2.5">
      <div className="text-[0.8125rem] font-medium leading-snug text-(--ui-text-primary)">{decision.title}</div>
      <div className={cn('mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5', META_CLASS)}>
        {decision.company_id && decision.company_name ? (
          <RowButton
            className="max-w-full truncate text-(--ui-text-tertiary) underline-offset-2 hover:text-(--ui-text-primary) hover:underline"
            onClick={() => openDetail({ kind: 'customer', id: decision.company_id as number })}
          >
            {decision.company_name}
          </RowButton>
        ) : null}
        {decision.deadline ? (
          <span className={cn(overdue && 'text-amber-600')}>
            {fill(text.decisions.deadline, { time: when(text, decision.deadline, now) })}
            {overdue ? ` · ${text.decisions.overdue}` : ''}
          </span>
        ) : (
          <span>{fill(text.decisions.waiting, { time: since(text, decision.created_at, now) })}</span>
        )}
        {more ? (
          <Button onClick={() => setOpen(value => !value)} size="inline" variant="text">
            {open ? text.decisions.less : text.decisions.more}
          </Button>
        ) : null}
      </div>
      {open && more ? (
        <div className="mt-2 space-y-1.5 whitespace-pre-wrap break-words text-xs leading-relaxed text-(--ui-text-secondary)">
          {decision.detail ? <div>{decision.detail}</div> : null}
          {decision.default_action ? (
            <div>
              <span className="text-(--ui-text-tertiary)">{text.decisions.defaultAction}{text.colon}</span>
              {decision.default_action}
            </div>
          ) : null}
        </div>
      ) : null}
      {decision.recommendation ? (
        <div className="mt-2 break-words text-xs leading-relaxed text-(--ui-text-secondary)">
          <span className="text-(--ui-text-tertiary)">{text.decisions.recommendation}{text.colon}</span>
          {decision.recommendation}
        </div>
      ) : null}
      {sent ? (
        <div className="mt-2 text-xs text-(--ui-text-tertiary)">{text.decisions.sent}</div>
      ) : (
        <div className="mt-2 flex flex-col items-start gap-1">
          {options.map(option => (
            <Button
              aria-pressed={picked === option}
              className="h-auto max-w-full whitespace-normal text-left"
              key={option}
              onClick={() => setPicked(current => (current === option ? null : option))}
              size="xs"
              variant={picked === option ? 'secondary' : 'outline'}
            >
              {option}
            </Button>
          ))}
          <div className="mt-1 flex items-center gap-2">
            {picked !== null ? (
              <>
                <Button onClick={send} size="xs">
                  {text.decisions.send}
                </Button>
                <Button onClick={() => setPicked(null)} size="xs" variant="text">
                  {text.decisions.cancel}
                </Button>
              </>
            ) : (
              <Button
                onClick={() => void draftToEmployee(fill(text.decisions.answerPrefix, { title: decision.title }))}
                size="xs"
                variant="text"
              >
                {text.decisions.write}
              </Button>
            )}
          </div>
        </div>
      )}
    </li>
  )
}

/** What waits for the boss, pinned above everything else in the right panel. */
export function Decisions() {
  const text = useProductText()
  const { data: board } = useBoard()
  const now = useNow()
  const decisions = [...(board?.decisions ?? [])].sort(byUrgency)

  return (
    <section className="flex max-h-[46%] min-h-0 shrink-0 flex-col border-b border-(--ui-stroke-tertiary)">
      <div className="flex h-10 shrink-0 items-center px-2">
        <SidebarPanelLabel meta={decisions.length > 0 ? decisions.length : undefined}>
          {text.decisions.title}
        </SidebarPanelLabel>
      </div>
      {decisions.length === 0 ? (
        <Quiet className="pb-3">{text.decisions.empty}</Quiet>
      ) : (
        <ul className="min-h-0 flex-1 divide-y divide-(--ui-stroke-tertiary) overflow-y-auto px-1.5 pb-1">
          {decisions.map(decision => (
            <DecisionItem decision={decision} key={decision.id} now={now} />
          ))}
        </ul>
      )}
    </section>
  )
}
