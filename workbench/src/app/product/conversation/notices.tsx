// One line each for what reaches the conversation without the boss typing it:
// an event the system delivered to the employee, and a result a piece of
// handed-out work brought back. The stored text was written for her; the boss
// is told what it was, and a click opens the customer or the job it is about.

import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

import { useJobCard } from '../api'
import { openDetail } from '../detail/store'
import { when } from '../format'
import { jobState, jobTitle } from '../labels'
import { useProductText } from '../messages'
import { META_CLASS, useNow } from '../parts'

import { eventLabel, resultJobId, systemEventId, systemEventKind, useEventInfo } from './events'

function NoticeLine({
  about,
  label,
  onOpen,
  time
}: {
  about?: null | string
  label: string
  onOpen?: () => void
  time?: string
}) {
  const body: ReactNode = (
    <>
      <span className="shrink-0 rounded-sm border border-(--ui-stroke-tertiary) px-1.5 text-[0.6875rem] leading-5 text-(--ui-text-secondary)">
        {label}
      </span>
      {about && <span className="min-w-0 truncate text-[0.8125rem] text-(--ui-text-secondary)">{about}</span>}
      {time && <span className={cn(META_CLASS, 'shrink-0 tabular-nums')}>{time}</span>}
    </>
  )

  return (
    <div className="flex w-full min-w-0 py-1 pl-(--message-text-indent)" data-product-notice="">
      {onOpen ? (
        <button
          className="-mx-1.5 flex min-w-0 max-w-full cursor-pointer items-center gap-2 rounded-md px-1.5 py-0.5 text-left transition-colors hover:bg-(--chrome-action-hover) hover:transition-none"
          onClick={onOpen}
          type="button"
        >
          {body}
        </button>
      ) : (
        <span className="flex min-w-0 max-w-full items-center gap-2 py-0.5">{body}</span>
      )}
    </div>
  )
}

/** The row for a message the system delivered to her: which of the seven kinds it was, and about whom. */
export function EventNotice({ text: delivered }: { text: string }) {
  const text = useProductText()
  const now = useNow()
  const { data } = useEventInfo(systemEventId(delivered))
  const company = data?.company

  return (
    <NoticeLine
      about={company?.name}
      label={text.event[eventLabel(data?.kind ?? systemEventKind(delivered))]}
      onOpen={company ? () => openDetail({ kind: 'customer', id: company.id }) : undefined}
      time={data ? when(text, data.created_at, now) : undefined}
    />
  )
}

/** The row for a result a piece of handed-out work brought back. */
export function ResultNotice({ text: delivered }: { text: string }) {
  const text = useProductText()
  const now = useNow()
  const id = resultJobId(delivered)
  const { data: job } = useJobCard(id ?? '')

  if (!id || !job) {
    return <NoticeLine label={text.event.workDone} />
  }

  return (
    <NoticeLine
      about={jobTitle(text, job)}
      label={jobState(job) === 'incomplete' ? text.event.blocked : text.event.workDone}
      onOpen={() => openDetail({ kind: 'job', id: job.id })}
      time={job.finished_at ? when(text, job.finished_at, now) : undefined}
    />
  )
}

/** Where the stock transcript draws its error card: one plain line, no diagnostics. */
export function TurnFailedNote() {
  const text = useProductText()

  return (
    <div className="my-1 text-[0.8125rem] leading-relaxed text-(--ui-text-secondary)" data-product-turn-failed="" role="alert">
      {text.conversation.failed}
    </div>
  )
}
