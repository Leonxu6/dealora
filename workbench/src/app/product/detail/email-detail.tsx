import { Badge } from '@/components/ui/badge'
import { RowButton } from '@/components/ui/row-button'

import { useEmail } from '../api'
import { when } from '../format'
import { fill, label, useProductText } from '../messages'
import { Quiet, useNow } from '../parts'
import { EmailRow } from '../right-panel/emails-tab'

import { DetailError, DetailHeader, DetailLoading, DetailSection, Fields, Verbatim } from './parts'
import { pushDetail } from './store'

/** One email as it is stored, and everything exchanged with the same customer. */
export function EmailDetail({ canGoBack, id }: { canGoBack: boolean; id: number }) {
  const text = useProductText()
  const now = useNow()
  const { data, isError, refetch } = useEmail(id)

  if (!data) {
    return (
      <>
        <DetailHeader canGoBack={canGoBack}>{text.tabs.emails}</DetailHeader>
        {isError ? <DetailError onRetry={() => void refetch()} /> : <DetailLoading />}
      </>
    )
  }

  const { company, email, thread } = data
  const incoming = email.direction === 'in'

  return (
    <>
      <DetailHeader
        canGoBack={canGoBack}
        meta={
          <>
            <Badge variant={incoming ? 'default' : 'muted'}>{incoming ? text.emails.in : text.emails.out}</Badge>
            <span>{label(text.emailKind, email.kind)}</span>
            <span>{when(text, email.created_at, now)}</span>
          </>
        }
      >
        {email.subject}
      </DetailHeader>
      <div className="min-h-0 flex-1 divide-y divide-(--ui-stroke-tertiary) overflow-y-auto">
        <section className="px-4 py-3.5">
          <Fields
            rows={[
              [text.email.from, email.from_addr],
              [text.email.to, email.to_addr],
              [text.email.time, when(text, email.created_at, now)],
              [
                text.email.customer,
                company ? (
                  <RowButton
                    className="text-left underline decoration-current/25 underline-offset-2 hover:decoration-current"
                    onClick={() => pushDetail({ kind: 'customer', id: company.id })}
                  >
                    {company.name}
                  </RowButton>
                ) : null
              ],
              [text.email.intent, email.intent ? label(text.intent, email.intent) : null]
            ]}
          />
          <Verbatim className="mt-4">{email.body}</Verbatim>
          <Quiet className="mt-3 px-0 py-0">{text.email.simulated}</Quiet>
        </section>
        <DetailSection meta={fill(text.email.threadCount, { n: thread.length })} title={text.email.thread}>
          <div className="-mx-2">
            {thread.map(message => (
              <EmailRow
                current={message.id === email.id}
                email={message}
                key={message.id}
                now={now}
                onOpen={() => pushDetail({ kind: 'email', id: message.id })}
                showCompany={false}
              />
            ))}
          </div>
        </DetailSection>
      </div>
    </>
  )
}
