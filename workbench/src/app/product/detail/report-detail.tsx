import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/tooltip'

import { useReport } from '../api'
import { when } from '../format'
import { jobTitle } from '../labels'
import { label, useProductText } from '../messages'
import { useNow } from '../parts'

import { DetailError, DetailHeader, DetailLoading, Formatted } from './parts'
import { pushDetail } from './store'

/** One report she filed, as stored: the conclusion, the body, and what it is about. */
export function ReportDetail({ canGoBack, id }: { canGoBack: boolean; id: number }) {
  const text = useProductText()
  const now = useNow()
  const { data, isError, refetch } = useReport(id)

  if (!data) {
    return (
      <>
        <DetailHeader canGoBack={canGoBack}>{text.log.report}</DetailHeader>
        {isError ? <DetailError onRetry={() => void refetch()} /> : <DetailLoading />}
      </>
    )
  }

  const { job, report } = data
  const company = report.company_id ? { id: report.company_id, name: report.company_name } : null

  return (
    <>
      <DetailHeader
        canGoBack={canGoBack}
        meta={
          <>
            <Badge variant="muted">{label(text.report.kind, report.kind)}</Badge>
            <span>{when(text, report.created_at, now)}</span>
          </>
        }
      >
        {report.title}
      </DetailHeader>
      <div className="min-h-0 flex-1 divide-y divide-(--ui-stroke-tertiary) overflow-y-auto" data-product-report={report.id}>
        <section className="px-4 py-3.5">
          <Formatted text={report.body} />
        </section>
        {job || company ? (
          <section className="flex flex-wrap gap-x-4 gap-y-1 px-4 py-3">
            {job ? (
              <Tip label={jobTitle(text, job)}>
                <Button onClick={() => pushDetail({ kind: 'job', id: job.id })} size="inline" variant="text">
                  {text.report.openJob}
                </Button>
              </Tip>
            ) : null}
            {company ? (
              <Tip label={company.name}>
                <Button onClick={() => pushDetail({ kind: 'customer', id: company.id })} size="inline" variant="text">
                  {text.report.openCustomer}
                </Button>
              </Tip>
            ) : null}
          </section>
        ) : null}
      </div>
    </>
  )
}
