// Building blocks of the detail panel: a header with back/close, sections,
// labelled fields and the two ways stored text is shown (as written, or as
// the markdown it was written in).

import type { ReactNode } from 'react'

import { MessageTextContent } from '@/components/assistant-ui/markdown-text'
import { Button } from '@/components/ui/button'
import { ErrorState } from '@/components/ui/error-state'
import { Loader } from '@/components/ui/loader'
import { ChevronLeft, X } from '@/lib/icons'
import { cn } from '@/lib/utils'

import { boundedLinks } from '../format'
import { useProductText } from '../messages'

import { backDetail, closeDetail } from './store'

export function DetailHeader({
  canGoBack,
  children,
  meta
}: {
  canGoBack: boolean
  children: ReactNode
  meta?: ReactNode
}) {
  const text = useProductText()

  return (
    <header className="flex shrink-0 items-start gap-2 border-b border-(--ui-stroke-tertiary) px-4 py-3">
      {canGoBack && (
        <Button aria-label={text.detail.back} className="-ml-1.5 mt-0.5" onClick={backDetail} size="icon-sm" variant="ghost">
          <ChevronLeft />
        </Button>
      )}
      <div className="min-w-0 flex-1">
        <h2 className="text-[0.9375rem] font-semibold leading-snug text-(--ui-text-primary)">{children}</h2>
        {meta ? <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-(--ui-text-tertiary)">{meta}</div> : null}
      </div>
      <Button aria-label={text.detail.close} className="-mr-1.5 mt-0.5" onClick={closeDetail} size="icon-sm" variant="ghost">
        <X />
      </Button>
    </header>
  )
}

export function DetailSection({ children, meta, title }: { children: ReactNode; meta?: ReactNode; title: string }) {
  return (
    <section className="px-4 py-3.5">
      <h3 className="mb-2 flex items-baseline gap-1.5 text-[0.6875rem] font-semibold uppercase tracking-[0.08em] text-(--ui-text-tertiary)">
        {title}
        {meta !== undefined && <span className="font-medium tracking-normal text-(--ui-text-quaternary)">{meta}</span>}
      </h3>
      {children}
    </section>
  )
}

/** Label/value pairs. A pair with nothing stored is left out rather than shown empty. */
export function Fields({ rows }: { rows: [label: string, value: ReactNode][] }) {
  const shown = rows.filter(([, value]) => value !== null && value !== undefined && value !== '' && value !== false)

  if (shown.length === 0) {
    return null
  }

  return (
    <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[0.8125rem]">
      {shown.map(([label, value]) => (
        <div className="contents" key={label}>
          <dt className="text-(--ui-text-tertiary)">{label}</dt>
          <dd className="min-w-0 whitespace-pre-wrap break-words text-(--ui-text-primary)">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Stored text exactly as written. */
export function Verbatim({ children, className }: { children: string; className?: string }) {
  return (
    <div className={cn('whitespace-pre-wrap break-words text-[0.8125rem] leading-relaxed text-(--ui-text-primary)', className)}>
      {children}
    </div>
  )
}

/** Stored text that was written as markdown (research notes), rendered the way the conversation renders it. */
export function Formatted({ text }: { text: string }) {
  return (
    <div className="min-w-0 text-[0.8125rem] leading-relaxed text-(--ui-text-primary)">
      <MessageTextContent media={false} text={boundedLinks(text)} />
    </div>
  )
}

export function DetailLoading() {
  const text = useProductText()

  return (
    <div className="grid flex-1 place-items-center text-(--ui-text-tertiary)">
      <Loader className="size-10" label={text.detail.loading} />
    </div>
  )
}

export function DetailError({ onRetry }: { onRetry: () => void }) {
  const text = useProductText()

  return (
    <div className="grid flex-1 place-items-center px-6">
      <ErrorState title={<p className="text-sm text-(--ui-text-secondary)">{text.detail.failed}</p>}>
        <Button className="justify-self-center" onClick={onRetry} size="sm" variant="secondary">
          {text.detail.retry}
        </Button>
      </ErrorState>
    </div>
  )
}

export function ExternalLink({ children, href }: { children: ReactNode; href: string }) {
  return (
    <a
      className="break-all text-(--ui-text-primary) underline decoration-current/25 underline-offset-2 hover:decoration-current"
      href={href}
      rel="noreferrer noopener"
      target="_blank"
    >
      {children}
    </a>
  )
}
