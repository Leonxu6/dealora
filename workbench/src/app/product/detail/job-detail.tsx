import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { RowButton } from '@/components/ui/row-button'
import { TextTab, TextTabMeta } from '@/components/ui/text-tab'
import { cn } from '@/lib/utils'

import { type CompanyRef, type JobDetail as JobData, type JobStep, useJob } from '../api'
import { pageLabel, span, when } from '../format'
import { jobReason, jobState, jobTitle } from '../labels'
import { fill, label, type ProductText, useProductText } from '../messages'
import { Quiet, useNow } from '../parts'

import { DetailError, DetailHeader, DetailLoading, DetailSection, ExternalLink, Verbatim } from './parts'
import { pushDetail } from './store'

type Tab = 'asked' | 'pages' | 'process' | 'result'

const RESULT_FIELDS = [
  ['found', 'found'],
  ['did', 'did'],
  ['changed', 'changed'],
  ['next_step_suggestion', 'nextStep'],
  ['needs_dora', 'needsDora']
] as const

function actionLine(text: ProductText, step: JobStep): string {
  const template = text.action[(step.action ?? 'other') as keyof ProductText['action']] ?? text.action.other

  return fill(template, {
    target: step.target,
    company: step.company?.name,
    skill: step.skill ? label(text.skill, step.skill) : ''
  })
}

function CompanyLink({ company }: { company: CompanyRef }) {
  return (
    <RowButton
      className="text-left underline decoration-current/25 underline-offset-2 hover:decoration-current"
      onClick={() => pushDetail({ kind: 'customer', id: company.id })}
    >
      {company.name}
    </RowButton>
  )
}

function clock(value: null | string): string {
  return value ? value.slice(11, 16) : ''
}

function PageLink({ url }: { url: string }) {
  const { host, path } = pageLabel(url)

  return (
    <ExternalLink href={url}>
      {host}
      {path ? <span className="text-(--ui-text-tertiary)">{path}</span> : null}
    </ExternalLink>
  )
}

function Step({ step }: { step: JobStep }) {
  const text = useProductText()

  if (step.kind === 'note') {
    return (
      <li className="py-1.5 pl-[3.25rem]">
        <Verbatim className="text-(--ui-text-secondary)">{step.text ?? ''}</Verbatim>
      </li>
    )
  }

  if (step.kind === 'thought') {
    return (
      <li className="flex gap-3 py-1.5">
        <span className="w-10 shrink-0 pt-0.5 text-right text-[0.6875rem] text-(--ui-text-quaternary)">
          {text.job.thought}
        </span>
        <Verbatim className="min-w-0 flex-1 text-xs text-(--ui-text-tertiary)">{step.text ?? ''}</Verbatim>
      </li>
    )
  }

  const line = actionLine(text, step)

  return (
    <li className="flex gap-3 py-1.5">
      <span className="w-10 shrink-0 pt-0.5 text-right text-[0.6875rem] tabular-nums text-(--ui-text-quaternary)">
        {clock(step.at)}
      </span>
      <div className="min-w-0 flex-1 text-[0.8125rem]">
        {step.purpose ? (
          <>
            <div className="text-(--ui-text-primary)">{step.purpose}</div>
            <div className="text-xs text-(--ui-text-tertiary)">{line}</div>
          </>
        ) : (
          <div className="break-words text-(--ui-text-primary)">{line}</div>
        )}
        {step.urls && step.urls.length > 0 ? (
          <ul className="mt-0.5 space-y-0.5 text-xs">
            {step.urls.map(url => (
              <li key={url}>
                <PageLink url={url} />
              </li>
            ))}
          </ul>
        ) : null}
        {step.ok === false ? <div className="mt-0.5 text-xs text-amber-600 dark:text-amber-300">{text.job.failedStep}</div> : null}
      </div>
    </li>
  )
}

function Result({ data }: { data: JobData }) {
  const text = useProductText()
  const result = data.result

  const fields = result
    ? RESULT_FIELDS.map(([key, name]) => [name, result[key]] as const).filter(
        (pair): pair is readonly [(typeof RESULT_FIELDS)[number][1], string] =>
          typeof pair[1] === 'string' && pair[1].trim() !== ''
      )
    : []

  if (fields.length === 0 && !data.result_text) {
    const reason = jobReason(text, data.job)

    return <Quiet className="px-4 py-4">{data.job.status === 'running' ? text.job.stillRunning : reason || text.job.noResult}</Quiet>
  }

  return (
    <>
      {fields.map(([name, value]) => (
        <DetailSection key={name} title={text.job[name]}>
          <Verbatim>{value}</Verbatim>
        </DetailSection>
      ))}
      {fields.length === 0 && data.result_text ? (
        <DetailSection title={text.job.result}>
          <Verbatim>{data.result_text}</Verbatim>
        </DetailSection>
      ) : null}
    </>
  )
}

/** One job in full: what was asked, each step, the result. Read-only. */
export function JobDetail({ canGoBack, id }: { canGoBack: boolean; id: string }) {
  const text = useProductText()
  const now = useNow()
  const { data, isError, refetch } = useJob(id)
  const [picked, setPicked] = useState<null | Tab>(null)

  if (!data) {
    return (
      <>
        <DetailHeader canGoBack={canGoBack}>{text.tabs.tasks}</DetailHeader>
        {isError ? <DetailError onRetry={() => void refetch()} /> : <DetailLoading />}
      </>
    )
  }

  const { job } = data
  const state = jobState(job)
  // A running job is read for what it is doing; a finished one for what came of it.
  const tab = picked ?? (state === 'running' ? 'process' : 'result')
  const actions = data.steps.filter(step => step.kind === 'action').length

  return (
    <>
      <DetailHeader
        canGoBack={canGoBack}
        meta={
          <>
            <Badge variant={state === 'running' ? 'default' : state === 'done' ? 'muted' : 'warn'}>
              {text.jobStatus[state]}
            </Badge>
            {state === 'incomplete' ? <span>{jobReason(text, job)}</span> : null}
            {job.company ? <CompanyLink company={job.company} /> : null}
            <span>
              {text.job.started} {when(text, job.created_at, now)}
            </span>
            {job.finished_at ? (
              <span>
                {text.job.finished} {when(text, job.finished_at, now)}
              </span>
            ) : null}
            {job.duration_ms ? <span>{fill(text.tasks.took, { time: span(text, job.duration_ms) })}</span> : null}
          </>
        }
      >
        {jobTitle(text, job)}
      </DetailHeader>
      <div className="flex h-9 shrink-0 items-center gap-3 border-b border-(--ui-stroke-tertiary) px-3.5">
        <TextTab active={tab === 'result'} onClick={() => setPicked('result')}>
          {text.job.result}
        </TextTab>
        <TextTab active={tab === 'process'} onClick={() => setPicked('process')}>
          {text.job.process}
          {actions > 0 ? <TextTabMeta>{fill(text.job.steps, { n: actions })}</TextTabMeta> : null}
        </TextTab>
        <TextTab active={tab === 'asked'} onClick={() => setPicked('asked')}>
          {text.job.asked}
        </TextTab>
        {data.pages.length > 0 ? (
          <TextTab active={tab === 'pages'} onClick={() => setPicked('pages')}>
            {text.job.pages}
            <TextTabMeta>{fill(text.job.pagesCount, { n: data.pages.length })}</TextTabMeta>
          </TextTab>
        ) : null}
      </div>
      <div className={cn('min-h-0 flex-1 overflow-y-auto', tab === 'result' && 'divide-y divide-(--ui-stroke-tertiary)')}>
        {tab === 'result' ? <Result data={data} /> : null}
        {tab === 'process' ? (
          data.steps.length === 0 ? (
            <Quiet className="px-4 py-4">{state === 'running' ? text.job.stillRunning : text.job.noProcess}</Quiet>
          ) : (
            <>
              <ol className="px-4 py-2">
                {data.steps.map((step, index) => (
                  <Step key={index} step={step} />
                ))}
              </ol>
              {state === 'running' ? <Quiet className="px-4 pb-4">{text.job.stillRunning}</Quiet> : null}
            </>
          )
        ) : null}
        {tab === 'asked' ? (
          <>
            <DetailSection title={text.job.goal}>
              <Verbatim>{data.goal}</Verbatim>
            </DetailSection>
            {data.brief.trim() && data.brief.trim() !== data.goal.trim() ? (
              <DetailSection title={text.job.asked}>
                <Verbatim>{data.brief}</Verbatim>
              </DetailSection>
            ) : null}
          </>
        ) : null}
        {tab === 'pages' ? (
          <ul className="space-y-1.5 px-4 py-3.5 text-[0.8125rem]">
            {data.pages.map(url => (
              <li key={url}>
                <PageLink url={url} />
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </>
  )
}
