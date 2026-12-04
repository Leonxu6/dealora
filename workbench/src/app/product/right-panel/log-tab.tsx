// The log: one Hong Kong day at a time, put together by the system from the
// records (the numbers, a timed line for each thing that happened, and the
// summary she filed at the end of the day). Nothing here is written for the
// log by the model. Each line opens what it is about.

import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/tooltip'
import { ChevronLeft, ChevronRight } from '@/lib/icons'
import { cn } from '@/lib/utils'

import { type DayLog, type DayLogEntry, useDayLog } from '../api'
import { openDetail } from '../detail/store'
import { clock, dayName, hongKongDay } from '../format'
import { jobState, jobTitle } from '../labels'
import { fill, label, type ProductText, useProductText } from '../messages'
import { GroupTitle, META_CLASS, PanelRow, Quiet, useNow } from '../parts'

interface LineView {
  label: string
  name: string
  open?: () => void
}

const named = (...parts: (null | string | undefined)[]) => parts.filter(Boolean).join(' · ')

/** What one entry says and what it opens, by kind. */
const LINES: Record<DayLogEntry['kind'], (entry: DayLogEntry, text: ProductText) => LineView> = {
  boss: (entry, text) => ({ label: text.event.boss, name: entry.text ?? '' }),
  reply: (entry, text) => ({
    label: text.event.reply,
    name: named(entry.company?.name, entry.email?.subject),
    open: entry.email ? () => openDetail({ kind: 'email', id: entry.email!.id }) : undefined
  }),
  sent: (entry, text) => ({
    label: label(text.log.sent, entry.email?.kind),
    name: named(entry.company?.name, entry.email?.subject),
    open: entry.email ? () => openDetail({ kind: 'email', id: entry.email!.id }) : undefined
  }),
  job: (entry, text) => ({
    label: text.log.job,
    name: entry.job ? jobTitle(text, entry.job) : '',
    open: entry.job ? () => openDetail({ kind: 'job', id: entry.job!.id }) : undefined
  }),
  jobDone: (entry, text) => ({
    label: entry.job && jobState(entry.job) === 'incomplete' ? text.event.blocked : text.event.workDone,
    name: entry.job ? jobTitle(text, entry.job) : '',
    open: entry.job ? () => openDetail({ kind: 'job', id: entry.job!.id }) : undefined
  }),
  question: (entry, text) => ({ label: text.log.question, name: entry.decision?.title ?? '', open: customer(entry) }),
  settled: (entry, text) => ({
    label: entry.decision?.status === 'cancelled' ? text.log.cancelled : text.log.resolved,
    name: entry.decision?.title ?? '',
    open: customer(entry)
  }),
  report: (entry, text) => ({
    label: entry.report ? label(text.report.kind, entry.report.kind) : text.log.report,
    name: entry.report?.title ?? '',
    open: entry.report ? () => openDetail({ kind: 'report', id: entry.report!.id }) : undefined
  }),
  followUp: (entry, text) => ({
    label: text.event.followUp,
    name: entry.company?.name ?? fill(text.log.followUps, { n: entry.count ?? 1 }),
    open: customer(entry)
  }),
  routine: (entry, text) => ({
    label: text.event.routine,
    name:
      (entry.count ?? 1) > 1
        ? entry.until
          ? fill(text.log.roundsUntil, { n: entry.count, clock: clock(entry.until) })
          : fill(text.log.rounds, { n: entry.count })
        : ''
  })
}

function customer(entry: DayLogEntry): (() => void) | undefined {
  const company = entry.company

  return company ? () => openDetail({ kind: 'customer', id: company.id }) : undefined
}

function EntryLine({ entry }: { entry: DayLogEntry }) {
  const text = useProductText()
  const line = (LINES[entry.kind] ?? LINES.routine)(entry, text)

  const body = (
    <>
      <span className={cn(META_CLASS, 'w-9 shrink-0 pt-px text-[0.75rem] tabular-nums')}>{clock(entry.at)}</span>
      <span className="shrink-0 rounded-sm border border-(--ui-stroke-tertiary) px-1.5 text-[0.6875rem] leading-5 text-(--ui-text-secondary)">
        {line.label}
      </span>
      {line.name && <span className="min-w-0 flex-1 truncate leading-5 text-(--ui-text-primary)">{line.name}</span>}
    </>
  )

  if (!line.open) {
    return (
      <div className="flex w-full min-w-0 items-start gap-2 px-2 py-1.5 text-[0.8125rem]" data-product-log-entry={entry.kind}>
        {body}
      </div>
    )
  }

  return (
    <div data-product-log-entry={entry.kind}>
      <PanelRow onClick={line.open}>{body}</PanelRow>
    </div>
  )
}

/** Markdown marks taken off, for the few lines of the summary shown before "read in full". */
function excerpt(markdown: string): string {
  return markdown
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}(#{1,6}\s+|[-*+]\s+|>\s?)/gm, '')
    .replace(/[*_`]+/g, '')
    .replace(/\n{2,}/g, '\n')
    .trim()
}

function Summary({ log }: { log: DayLog }) {
  const text = useProductText()
  const summary = log.summary

  if (!summary) {
    return <Quiet>{log.today ? fill(text.log.summaryLater, { time: log.review_time }) : text.log.noSummary}</Quiet>
  }

  return (
    <div className="mx-2 rounded-lg border border-(--ui-stroke-secondary) px-3 py-2.5" data-product-log-summary="">
      <div className="text-[0.8125rem] font-medium text-(--ui-text-primary)">{summary.title}</div>
      <p className="mt-1 line-clamp-4 whitespace-pre-line text-xs leading-relaxed text-(--ui-text-secondary)">
        {excerpt(summary.body)}
      </p>
      <div className="mt-1.5 flex items-center gap-2">
        <Button onClick={() => openDetail({ kind: 'report', id: summary.id })} size="inline" variant="text">
          {text.log.readAll}
        </Button>
        <span className={META_CLASS}>{clock(summary.created_at)}</span>
      </div>
    </div>
  )
}

function Numbers({ numbers }: { numbers: DayLog['numbers'] }) {
  const text = useProductText()

  const items = [
    [text.top.found, numbers.companies_found],
    [text.top.researched, numbers.researched],
    [text.top.emailed, numbers.emails_first + numbers.emails_follow_up],
    [text.top.replies, numbers.replies],
    [text.top.demos, numbers.demos],
    [text.log.jobsDone, numbers.jobs_done]
  ] as const

  return (
    <dl className="grid grid-cols-3 gap-x-2 gap-y-2 px-2 pt-1" data-product-log-numbers="">
      {items.map(([name, value]) => (
        <div className="min-w-0" key={name}>
          <dt className="truncate text-[0.6875rem] text-(--ui-text-tertiary)">{name}</dt>
          <dd
            className={cn(
              'text-base tabular-nums leading-tight',
              value > 0 ? 'text-(--ui-text-primary)' : 'text-(--ui-text-quaternary)'
            )}
          >
            {value}
          </dd>
        </div>
      ))}
    </dl>
  )
}

/** The log tab. Opens on today; the arrows walk back to the first day of records. */
export function LogTab() {
  const text = useProductText()
  const now = useNow(60_000)
  const [day, setDay] = useState<null | string>(null)
  const { data: log, isError } = useDayLog(day)

  if (!log) {
    return isError ? <Quiet className="px-3.5">{text.log.failed}</Quiet> : null
  }

  return (
    <div className="px-1.5 pb-4" data-product-log={log.day}>
      <div className="flex items-center gap-1 px-1 pt-1">
        <Tip label={text.log.previous}>
          <Button
            aria-label={text.log.previous}
            disabled={!log.previous}
            onClick={() => setDay(log.previous)}
            size="icon-sm"
            variant="ghost"
          >
            <ChevronLeft />
          </Button>
        </Tip>
        <span className="min-w-0 flex-1 text-center text-[0.8125rem] font-medium text-(--ui-text-primary)">
          {dayName(text, log.day, now)}
        </span>
        <Tip label={text.log.next}>
          <Button
            aria-label={text.log.next}
            disabled={!log.next}
            // Walking forward onto today goes back to following today (and its refresh).
            onClick={() => setDay(log.next === hongKongDay(now) ? null : log.next)}
            size="icon-sm"
            variant="ghost"
          >
            <ChevronRight />
          </Button>
        </Tip>
      </div>

      <Numbers numbers={log.numbers} />

      <GroupTitle>{text.log.summary}</GroupTitle>
      <Summary log={log} />

      <GroupTitle meta={log.entries.length || undefined}>{text.log.entries}</GroupTitle>
      {log.entries.length === 0 ? (
        <Quiet>{text.log.empty}</Quiet>
      ) : (
        log.entries.map(entry => <EntryLine entry={entry} key={`${entry.kind}:${entry.at}:${keyOf(entry)}`} />)
      )}
    </div>
  )
}

function keyOf(entry: DayLogEntry): string {
  return String(entry.email?.id ?? entry.job?.id ?? entry.decision?.id ?? entry.report?.id ?? entry.company?.id ?? '')
}
