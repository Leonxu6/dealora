import { type ReactNode, useState } from 'react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import { type AgendaItem, type JobSummary, useBoard } from '../api'
import { openDetail } from '../detail/store'
import { isPast, since, span, when } from '../format'
import { jobReason, jobState, jobTitle } from '../labels'
import { fill, label, type ProductText, useProductText } from '../messages'
import { GroupTitle, JobMark, META_CLASS, PanelRow, Quiet, useNow } from '../parts'

const FIRST = 8

export function jobMeta(text: ProductText, job: JobSummary, now: Date): string {
  const state = jobState(job)

  if (state === 'running') {
    return [fill(text.tasks.elapsed, { time: since(text, job.created_at, now) }), job.doing?.purpose ?? '']
      .filter(Boolean)
      .join(' · ')
  }

  const finished = when(text, job.finished_at ?? job.created_at, now)

  if (state === 'incomplete') {
    return [text.jobStatus.incomplete, jobReason(text, job), finished].filter(Boolean).join(' · ')
  }

  return [finished, job.duration_ms ? fill(text.tasks.took, { time: span(text, job.duration_ms) }) : '']
    .filter(Boolean)
    .join(' · ')
}

export function JobRow({ job, now, onOpen }: { job: JobSummary; now: Date; onOpen: () => void }) {
  const text = useProductText()

  return (
    <PanelRow onClick={onOpen}>
      <JobMark job={job} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-(--ui-text-primary)">{jobTitle(text, job)}</span>
        <span className={cn('block truncate', META_CLASS)}>{jobMeta(text, job, now)}</span>
      </span>
    </PanelRow>
  )
}

function AgendaRow({ item, now }: { item: AgendaItem; now: Date }) {
  const text = useProductText()
  const company = item.company
  const due = isPast(item.due_at, now)

  const body = (
    <>
      <span className="grid h-5 w-3 shrink-0 place-items-center">
        <span className={cn('size-1.5 rounded-full', due ? 'bg-amber-500' : 'bg-(--ui-stroke-secondary)')} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-(--ui-text-primary)">{item.title}</span>
        <span className={cn('block truncate', META_CLASS)}>
          {[
            due ? text.time.overdue : '',
            when(text, item.due_at, now),
            item.recur ? text.tasks.recurring : label(text.agendaKind, item.kind),
            company?.name ?? ''
          ]
            .filter(Boolean)
            .join(' · ')}
        </span>
      </span>
    </>
  )

  if (!company) {
    return <div className="flex min-w-0 items-start gap-2 px-2 py-1.5 text-[0.8125rem]">{body}</div>
  }

  return <PanelRow onClick={() => openDetail({ kind: 'customer', id: company.id })}>{body}</PanelRow>
}

function Capped<T>({ items, render }: { items: T[]; render: (item: T) => ReactNode }) {
  const text = useProductText()
  const [all, setAll] = useState(false)

  return (
    <>
      {(all ? items : items.slice(0, FIRST)).map(render)}
      {items.length > FIRST && (
        <div className="px-2 py-1">
          <Button onClick={() => setAll(value => !value)} size="inline" variant="text">
            {all ? text.tasks.showLess : fill(text.tasks.showAll, { n: items.length })}
          </Button>
        </div>
      )}
    </>
  )
}

/** What she is doing, what comes next, what she finished. */
export function TasksTab() {
  const text = useProductText()
  const { data: board } = useBoard()
  const now = useNow()

  if (!board) {
    return null
  }

  return (
    <div className="px-1.5 pb-4">
      <GroupTitle meta={board.running.length || undefined}>{text.tasks.running}</GroupTitle>
      {board.running.length === 0 ? (
        <Quiet>{text.tasks.emptyRunning}</Quiet>
      ) : (
        board.running.map(job => (
          <JobRow job={job} key={job.id} now={now} onOpen={() => openDetail({ kind: 'job', id: job.id })} />
        ))
      )}

      <GroupTitle meta={board.upcoming.length || undefined}>{text.tasks.upcoming}</GroupTitle>
      {board.upcoming.length === 0 ? (
        <Quiet>{text.tasks.emptyUpcoming}</Quiet>
      ) : (
        <Capped items={board.upcoming} render={item => <AgendaRow item={item} key={item.id} now={now} />} />
      )}

      <GroupTitle>{text.tasks.recent}</GroupTitle>
      {board.recent.length === 0 ? (
        <Quiet>{text.tasks.emptyRecent}</Quiet>
      ) : (
        <Capped
          items={board.recent}
          render={job => (
            <JobRow job={job} key={job.id} now={now} onOpen={() => openDetail({ kind: 'job', id: job.id })} />
          )}
        />
      )}
    </div>
  )
}
