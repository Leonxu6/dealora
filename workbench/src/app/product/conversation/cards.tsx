// Cards in the conversation for what the employee sends the boss on purpose:
// a report (`::report{id="…"}`) and a question (`::decision{id="…"}`). The
// plugin on her side adds the directive to her reply; the card reads the
// stored record, so it shows exactly what she filed.

import type { ReactNode } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import { useDecision, useJobCard, useReport } from '../api'
import { Formatted } from '../detail/parts'
import { openDetail } from '../detail/store'
import { isPast, since, span, when } from '../format'
import { jobReason, jobState, jobTitle } from '../labels'
import { fill, label, useProductText } from '../messages'
import { JobMark, META_CLASS, useNow } from '../parts'

function Card({ children, tone }: { children: ReactNode; tone?: 'ask' }) {
  return (
    <div
      className={cn(
        'my-2 rounded-lg border px-3.5 py-3',
        tone === 'ask' ? 'border-amber-500/40' : 'border-(--ui-stroke-secondary)'
      )}
    >
      {children}
    </div>
  )
}

function Gone() {
  const text = useProductText()

  return <div className={cn('my-1', META_CLASS)}>{text.report.missing}</div>
}

function Line({ children, title }: { children: ReactNode; title: string }) {
  const text = useProductText()

  return (
    <div className="mt-2 text-[0.8125rem] leading-relaxed">
      <span className="text-(--ui-text-tertiary)">{title}{text.colon}</span>
      <span className="text-(--ui-text-primary)">{children}</span>
    </div>
  )
}

function ReportCard({ id }: { id: number }) {
  const text = useProductText()
  const now = useNow()
  const { data, isError } = useReport(id)

  if (isError) {
    return <Gone />
  }

  if (!data) {
    return null
  }

  const { job, report } = data

  return (
    <Card>
      <div className={cn('flex items-center gap-2', META_CLASS)}>
        <Badge variant="muted">{label(text.report.kind, report.kind)}</Badge>
        <span>{when(text, report.created_at, now)}</span>
      </div>
      <div className="mt-1.5 text-sm font-medium text-(--ui-text-primary)">{report.title}</div>
      {report.body ? (
        <div className="mt-1">
          <Formatted text={report.body} />
        </div>
      ) : null}
      {job || report.company_id ? (
        <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
          {job ? (
            <Button onClick={() => openDetail({ kind: 'job', id: job.id })} size="inline" variant="text">
              {text.report.openJob}
            </Button>
          ) : null}
          {report.company_id ? (
            <Button
              onClick={() => openDetail({ kind: 'customer', id: report.company_id as number })}
              size="inline"
              variant="text"
            >
              {report.company_name || text.report.openCustomer}
            </Button>
          ) : null}
        </div>
      ) : null}
    </Card>
  )
}

function DecisionCard({ id }: { id: number }) {
  const text = useProductText()
  const now = useNow()
  const { data: decision, isError } = useDecision(id)

  if (isError) {
    return <Gone />
  }

  if (!decision) {
    return null
  }

  const pending = decision.status === 'pending'
  const overdue = pending && isPast(decision.deadline, now)
  const options = decision.options ?? []

  return (
    <Card tone={pending ? 'ask' : undefined}>
      <div className={cn('flex flex-wrap items-center gap-2', META_CLASS)}>
        <Badge variant={pending ? 'warn' : 'muted'}>{text.report.question}</Badge>
        {decision.deadline ? (
          <span className={cn(overdue && 'text-amber-600')}>
            {fill(text.decisions.deadline, { time: when(text, decision.deadline, now) })}
            {overdue ? ` · ${text.decisions.overdue}` : ''}
          </span>
        ) : null}
        {decision.company_id && decision.company_name ? (
          <Button
            onClick={() => openDetail({ kind: 'customer', id: decision.company_id as number })}
            size="inline"
            variant="text"
          >
            {decision.company_name}
          </Button>
        ) : null}
      </div>
      <div className="mt-1.5 text-sm font-medium text-(--ui-text-primary)">{decision.title}</div>
      {decision.detail ? (
        <div className="mt-1">
          <Formatted text={decision.detail} />
        </div>
      ) : null}
      {options.length > 0 ? (
        <div className="mt-2 text-[0.8125rem] leading-relaxed">
          <div className="text-(--ui-text-tertiary)">{text.report.options}</div>
          <ol className="mt-0.5 list-decimal space-y-0.5 pl-5 text-(--ui-text-primary)">
            {options.map(option => (
              <li key={option}>{option}</li>
            ))}
          </ol>
        </div>
      ) : null}
      {decision.recommendation ? <Line title={text.decisions.recommendation}>{decision.recommendation}</Line> : null}
      {decision.default_action ? <Line title={text.decisions.defaultAction}>{decision.default_action}</Line> : null}
      <div className={cn('mt-2.5', META_CLASS)}>
        {pending
          ? text.report.inPanel
          : [text.decisions.resolved, decision.answer].filter(Boolean).join(text.colon)}
      </div>
    </Card>
  )
}

/** A piece of work she handed out, at the place in the conversation where she did: what it is,
 *  what it is doing now, how long it has run or took. A click opens the whole job beside the conversation. */
function JobCard({ id }: { id: string }) {
  const text = useProductText()
  const now = useNow(10_000)
  const { data: job, isError } = useJobCard(id)

  if (isError) {
    return <Gone />
  }

  if (!job) {
    return null
  }

  const state = jobState(job)

  const meta =
    state === 'running'
      ? fill(text.tasks.elapsed, { time: since(text, job.created_at, now) })
      : state === 'done'
        ? [text.jobStatus.done, job.duration_ms ? fill(text.tasks.took, { time: span(text, job.duration_ms) }) : '']
            .filter(Boolean)
            .join(' · ')
        : [text.jobStatus.incomplete, jobReason(text, job)].filter(Boolean).join(' · ')

  return (
    <button
      className="my-1.5 flex w-full min-w-0 cursor-pointer items-start gap-2 rounded-lg border border-(--ui-stroke-secondary) px-3 py-2 text-left transition-colors hover:bg-(--chrome-action-hover) hover:transition-none"
      onClick={() => openDetail({ kind: 'job', id: job.id })}
      type="button"
    >
      <JobMark job={job} />
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-baseline gap-2">
          <span className="min-w-0 flex-1 truncate text-[0.8125rem] font-medium text-(--ui-text-primary)">
            {jobTitle(text, job)}
          </span>
          <span className={cn('shrink-0 tabular-nums', META_CLASS)}>{meta}</span>
        </span>
        {state === 'running' && job.doing?.purpose ? (
          <span className="mt-0.5 block truncate text-xs text-(--ui-text-tertiary)">{job.doing.purpose}</span>
        ) : null}
      </span>
    </button>
  )
}

interface DirectiveProps {
  attrs: Record<string, string | undefined>
}

const numbered = (attrs: DirectiveProps['attrs']): number => Number.parseInt(attrs.id ?? '', 10)

export function ReportDirective({ attrs }: DirectiveProps) {
  const id = numbered(attrs)

  return Number.isFinite(id) ? <ReportCard id={id} /> : null
}

export function DecisionDirective({ attrs }: DirectiveProps) {
  const id = numbered(attrs)

  return Number.isFinite(id) ? <DecisionCard id={id} /> : null
}

export function JobDirective({ attrs }: DirectiveProps) {
  const id = attrs.id || attrs.task || ''

  return id ? <JobCard id={id} /> : null
}
