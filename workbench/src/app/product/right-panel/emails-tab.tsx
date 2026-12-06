import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { cn } from '@/lib/utils'

import { type Email, useEmailList } from '../api'
import { openDetail } from '../detail/store'
import { when } from '../format'
import { useProductText } from '../messages'
import { META_CLASS, PanelRow, Quiet, useNow } from '../parts'

type Filter = 'all' | 'in' | 'out'

export function EmailRow({
  current = false,
  email,
  now,
  onOpen,
  showCompany = true
}: {
  current?: boolean
  email: Email
  now: Date
  onOpen: () => void
  showCompany?: boolean
}) {
  const text = useProductText()
  const incoming = email.direction === 'in'

  return (
    <PanelRow className={cn(current && 'bg-(--ui-row-active-background)')} onClick={onOpen}>
      {/* Both labels share one cell, the other one hidden, so the column is as wide as the longer of
          the two in every language ("Received" is far wider than 收到) and the subjects line up. */}
      <span className="mt-0.5 grid shrink-0 text-[0.6875rem] leading-4">
        <span className={cn('col-start-1 row-start-1 font-medium text-(--ui-accent)', !incoming && 'invisible')}>
          {text.emails.in}
        </span>
        <span className={cn('col-start-1 row-start-1 text-(--ui-text-quaternary)', incoming && 'invisible')}>
          {text.emails.out}
        </span>
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-center gap-1.5">
          <span className="min-w-0 truncate text-(--ui-text-primary)">{email.subject}</span>
          {incoming && email.status === 'unread' ? (
            <Badge size="xs" variant="warn">
              {text.emails.unhandled}
            </Badge>
          ) : null}
        </span>
        <span className={cn('block truncate', META_CLASS)}>
          {[showCompany ? (email.company_name ?? '') : '', when(text, email.created_at, now)].filter(Boolean).join(' · ')}
        </span>
      </span>
    </PanelRow>
  )
}

/** Every email she has sent or received, newest first. */
export function EmailsTab() {
  const text = useProductText()
  const { data } = useEmailList()
  const now = useNow()
  const [filter, setFilter] = useState<Filter>('all')

  if (!data) {
    return null
  }

  if (data.length === 0) {
    return <Quiet className="px-3.5 pt-3">{text.emails.empty}</Quiet>
  }

  const emails = filter === 'all' ? data : data.filter(email => email.direction === filter)

  return (
    <div className="px-1.5 pb-4">
      <div className="px-2 pb-1.5 pt-2.5">
        <SegmentedControl
          onChange={setFilter}
          options={[
            { id: 'all', label: text.emails.filterAll },
            { id: 'in', label: text.emails.filterIn },
            { id: 'out', label: text.emails.filterOut }
          ]}
          sizing="content"
          value={filter}
        />
      </div>
      {emails.map(email => (
        <EmailRow email={email} key={email.id} now={now} onOpen={() => openDetail({ kind: 'email', id: email.id })} />
      ))}
    </div>
  )
}
