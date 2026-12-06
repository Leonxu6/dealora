import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { TextTab, TextTabMeta } from '@/components/ui/text-tab'
import { cn } from '@/lib/utils'

import { type CompanyHistoryEvent, type CustomerDetail as CustomerData, useCustomer } from '../api'
import { when } from '../format'
import { plainWords } from '../labels'
import { fill, label, type ProductText, useProductText } from '../messages'
import { META_CLASS, Quiet, useNow } from '../parts'
import { EmailRow } from '../right-panel/emails-tab'
import { JobRow } from '../right-panel/tasks-tab'

import {
  DetailError,
  DetailHeader,
  DetailLoading,
  DetailSection,
  ExternalLink,
  Fields,
  Formatted,
  Verbatim
} from './parts'
import { pushDetail } from './store'

type Tab = 'emails' | 'history' | 'notes' | 'process' | 'record'

const asText = (value: unknown): string => (typeof value === 'string' ? value : '')

/** One stored event in the boss's words; null for an event with nothing to say. */
function historyLine(text: ProductText, event: CompanyHistoryEvent): null | string {
  const detail = event.detail ?? {}

  switch (event.kind) {
    case 'added':
      return text.history.added

    case 'stage':
      return fill(text.history.stage, {
        from: label(text.stage, asText(detail.from)),
        to: label(text.stage, asText(detail.to))
      })

    case 'email_out':
      return fill(text.history.email_out, { subject: asText(detail.subject) })

    case 'email_in':
      return fill(text.history.email_in, { subject: asText(detail.subject) })

    case 'next_step':
      return [text.history.next_step, asText(detail.next_action) || asText(detail.title)].filter(Boolean).join(text.colon)

    case 'note':
      return [text.history.note, asText(detail.note) || asText(detail.text)].filter(Boolean).join(text.colon)
    case 'updated': {
      // A stage change is recorded as its own event; listing it again here would say it twice.
      const fields = Object.keys(detail)
        .filter(field => field !== 'stage' && field in text.field)
        .map(field => text.field[field as keyof ProductText['field']])

      return fields.length > 0 ? fill(text.history.updated, { fields: fields.join(text.listSeparator) }) : null
    }

    default:
      return null
  }
}

function Record({ data, now }: { data: CustomerData; now: Date }) {
  const text = useProductText()
  const { agenda, company, decisions } = data
  const fit = { yes: text.customer.fitYes, no: text.customer.fitNo, unsure: text.customer.fitUnsure }[company.fit ?? '']

  const contact = [company.contact_name, company.contact_role, company.contact_email].filter(Boolean).join(' · ')

  return (
    <>
      <DetailSection title={text.customer.record}>
        <Fields
          rows={[
            [text.customer.website, company.website ? <ExternalLink href={company.website}>{company.website}</ExternalLink> : null],
            [text.customer.industry, company.industry],
            [text.customer.location, company.location],
            [text.customer.fit, fit],
            [text.customer.need, company.need],
            [text.customer.evidence, company.evidence],
            [text.customer.contact, contact],
            [text.customer.contactSource, plainWords(text, company.contact_source)],
            [text.customer.source, plainWords(text, company.source)],
            [text.email.intent, company.last_intent ? label(text.intent, company.last_intent) : null],
            [text.customer.closeReason, company.close_reason],
            [text.customer.added, when(text, company.created_at, now)]
          ]}
        />
        {company.do_not_contact ? (
          <Badge className="mt-3" variant="warn">
            {text.customer.doNotContact}
          </Badge>
        ) : null}
      </DetailSection>
      <DetailSection title={text.customer.nextStep}>
        {agenda.length === 0 && !company.next_action ? (
          <Quiet className="px-0 py-0">{text.customer.noNextStep}</Quiet>
        ) : (
          <ul className="space-y-1.5 text-[0.8125rem]">
            {agenda.length === 0 && company.next_action ? (
              <li>
                <div className="text-(--ui-text-primary)">{company.next_action}</div>
                <div className={META_CLASS}>{when(text, company.next_action_at, now)}</div>
              </li>
            ) : null}
            {agenda.map(item => (
              <li key={item.id}>
                <div className="text-(--ui-text-primary)">{item.title}</div>
                <div className={META_CLASS}>
                  {[when(text, item.due_at, now), label(text.agendaKind, item.kind)].filter(Boolean).join(' · ')}
                </div>
                {item.note ? <Verbatim className="mt-0.5 text-xs text-(--ui-text-secondary)">{item.note}</Verbatim> : null}
              </li>
            ))}
          </ul>
        )}
      </DetailSection>
      {decisions.length > 0 ? (
        <DetailSection meta={decisions.length} title={text.customer.decisions}>
          <ul className="space-y-2 text-[0.8125rem]">
            {decisions.map(decision => (
              <li key={decision.id}>
                <div className="font-medium text-(--ui-text-primary)">{decision.title}</div>
                {decision.detail ? (
                  <Verbatim className="mt-0.5 text-xs text-(--ui-text-secondary)">{decision.detail}</Verbatim>
                ) : null}
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}
    </>
  )
}

/** One customer: the record, the research notes as written, the work done, the emails, the history. */
export function CustomerDetail({ canGoBack, id }: { canGoBack: boolean; id: number | string }) {
  const text = useProductText()
  const now = useNow()
  const { data, isError, refetch } = useCustomer(id)
  const [tab, setTab] = useState<Tab>('record')

  if (!data) {
    return (
      <>
        <DetailHeader canGoBack={canGoBack}>{text.tabs.customers}</DetailHeader>
        {isError ? <DetailError onRetry={() => void refetch()} /> : <DetailLoading />}
      </>
    )
  }

  const { company, emails, history, jobs, notes } = data

  const lines = history
    .map(event => ({ event, line: historyLine(text, event) }))
    .filter((entry): entry is { event: CompanyHistoryEvent; line: string } => entry.line !== null)

  const tabs: { count?: number; id: Tab; title: string }[] = [
    { id: 'record', title: text.customer.record },
    { id: 'notes', title: text.customer.notes },
    { id: 'process', title: text.customer.process, count: jobs.length },
    { id: 'emails', title: text.customer.emails, count: emails.length },
    { id: 'history', title: text.customer.history }
  ]

  return (
    <>
      <DetailHeader
        canGoBack={canGoBack}
        meta={
          <>
            <Badge variant="muted">{label(text.stage, company.stage)}</Badge>
            {company.industry ? <span>{company.industry}</span> : null}
            {company.location ? <span>{company.location}</span> : null}
          </>
        }
      >
        {company.name}
      </DetailHeader>
      <div className="flex h-9 shrink-0 items-center gap-3 border-b border-(--ui-stroke-tertiary) px-3.5">
        {tabs.map(item => (
          <TextTab active={tab === item.id} key={item.id} onClick={() => setTab(item.id)}>
            {item.title}
            {item.count ? <TextTabMeta>{item.count}</TextTabMeta> : null}
          </TextTab>
        ))}
      </div>
      <div className={cn('min-h-0 flex-1 overflow-y-auto', tab === 'record' && 'divide-y divide-(--ui-stroke-tertiary)')}>
        {tab === 'record' ? <Record data={data} now={now} /> : null}
        {tab === 'notes' ? (
          notes ? (
            <div className="px-4 py-3.5">
              <Formatted text={notes} />
            </div>
          ) : (
            <Quiet className="px-4 py-4">{text.customer.noNotes}</Quiet>
          )
        ) : null}
        {tab === 'process' ? (
          jobs.length === 0 ? (
            <Quiet className="px-4 py-4">{text.customer.noProcess}</Quiet>
          ) : (
            <div className="px-2 py-2">
              {jobs.map(job => (
                <JobRow job={job} key={job.id} now={now} onOpen={() => pushDetail({ kind: 'job', id: job.id })} />
              ))}
            </div>
          )
        ) : null}
        {tab === 'emails' ? (
          emails.length === 0 ? (
            <Quiet className="px-4 py-4">{text.customer.noEmails}</Quiet>
          ) : (
            <div className="px-2 py-2">
              {emails.map(email => (
                <EmailRow
                  email={email}
                  key={email.id}
                  now={now}
                  onOpen={() => pushDetail({ kind: 'email', id: email.id })}
                  showCompany={false}
                />
              ))}
            </div>
          )
        ) : null}
        {tab === 'history' ? (
          lines.length === 0 ? (
            <Quiet className="px-4 py-4">{text.customer.noHistory}</Quiet>
          ) : (
            <ol className="space-y-2 px-4 py-3.5 text-[0.8125rem]">
              {lines.map(({ event, line }) => (
                <li className="flex gap-3" key={event.id}>
                  <span className={cn('w-24 shrink-0 pt-0.5 tabular-nums', META_CLASS)}>{when(text, event.ts, now)}</span>
                  <span className="min-w-0 flex-1 break-words text-(--ui-text-primary)">{line}</span>
                </li>
              ))}
            </ol>
          )
        ) : null}
      </div>
    </>
  )
}
