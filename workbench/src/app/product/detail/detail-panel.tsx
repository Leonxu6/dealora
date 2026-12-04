import { useStore } from '@nanostores/react'
import { useEffect } from 'react'

import { CustomerDetail } from './customer-detail'
import { EmailDetail } from './email-detail'
import { JobDetail } from './job-detail'
import { MaterialDetail } from './material-detail'
import { ReportDetail } from './report-detail'
import { SettingsDetail } from './settings-detail'
import { $detailStack, closeDetail, type DetailItem } from './store'

const TYPING = 'input, textarea, select, [contenteditable="true"], [contenteditable=""]'

function DetailBody({ canGoBack, item }: { canGoBack: boolean; item: DetailItem }) {
  switch (item.kind) {
    case 'customer':
      return <CustomerDetail canGoBack={canGoBack} id={item.id} />

    case 'email':
      return <EmailDetail canGoBack={canGoBack} id={item.id} />

    case 'job':
      return <JobDetail canGoBack={canGoBack} id={item.id} />

    case 'material':
      return <MaterialDetail canGoBack={canGoBack} name={item.id} />

    case 'report':
      return <ReportDetail canGoBack={canGoBack} id={item.id} />

    case 'settings':
      return <SettingsDetail canGoBack={canGoBack} />
  }
}

/**
 * Anything opened — an email, a customer, a job — slides in here, over the
 * right panel and part of the conversation. It is not a dialog: the
 * conversation stays usable beside it, and Escape (outside a text field)
 * closes it.
 */
export function DetailPanel() {
  const stack = useStore($detailStack)
  const item = stack[stack.length - 1]
  const open = Boolean(item)

  useEffect(() => {
    if (!open) {
      return
    }

    const onKey = (event: KeyboardEvent) => {
      const target = event.target instanceof Element ? event.target : null

      if (event.key !== 'Escape' || event.defaultPrevented || target?.closest(TYPING)) {
        return
      }

      closeDetail()
    }

    window.addEventListener('keydown', onKey)

    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  if (!item) {
    return null
  }

  return (
    <aside
      className="absolute inset-y-0 right-0 z-30 flex w-[max(34rem,56%)] max-w-full flex-col border-l border-(--stroke-nous) bg-(--ui-bg-elevated) shadow-nous animate-in fade-in-0 slide-in-from-right-4 duration-150 motion-reduce:animate-none"
      data-product-detail
    >
      <DetailBody canGoBack={stack.length > 1} item={item} key={`${item.kind}:${item.id}`} />
    </aside>
  )
}
