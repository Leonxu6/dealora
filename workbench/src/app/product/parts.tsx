// Small presentational pieces shared by the product shell's panels. Rows and
// labels follow the stock sidebar's metrics so the panels read as part of the
// same app.

import { type ReactNode, useEffect, useState } from 'react'

import { StatusDot, type StatusTone } from '@/components/status-dot'
import { GlyphSpinner } from '@/components/ui/glyph-spinner'
import { RowButton } from '@/components/ui/row-button'
import { cn } from '@/lib/utils'

import type { JobSummary } from './api'
import { jobState } from './labels'

export const META_CLASS = 'text-[0.6875rem] text-(--ui-text-quaternary)'

export function PanelRow({
  children,
  className,
  onClick
}: {
  children: ReactNode
  className?: string
  onClick?: () => void
}) {
  return (
    <RowButton
      className={cn(
        'flex w-full min-w-0 items-start gap-2 rounded-md px-2 py-1.5 text-left text-[0.8125rem] transition-colors hover:bg-(--chrome-action-hover) hover:transition-none',
        className
      )}
      onClick={onClick}
    >
      {children}
    </RowButton>
  )
}

export function GroupTitle({ children, meta }: { children: ReactNode; meta?: ReactNode }) {
  return (
    <h3 className="flex items-baseline gap-1.5 px-2 pb-1 pt-3 text-[0.6875rem] font-medium text-(--ui-text-tertiary)">
      {children}
      {meta !== undefined && <span className="tabular-nums text-(--ui-text-quaternary)">{meta}</span>}
    </h3>
  )
}

export function Quiet({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn('px-2 py-2 text-xs text-(--ui-text-quaternary)', className)}>{children}</p>
}

const JOB_TONE: Record<ReturnType<typeof jobState>, StatusTone> = { running: 'good', done: 'muted', incomplete: 'warn' }

/** The state mark in front of a job: a spinner while it runs, a dot afterwards. */
export function JobMark({ job }: { job: Pick<JobSummary, 'status'> }) {
  const state = jobState(job)

  return (
    <span className="grid h-5 w-3 shrink-0 place-items-center">
      {state === 'running' ? (
        <GlyphSpinner className="text-xs text-(--ui-text-secondary)" />
      ) : (
        <StatusDot tone={JOB_TONE[state]} />
      )}
    </span>
  )
}

/** Re-render on a timer so "running for 3 minutes" and "waiting 2 hours" stay true. */
export function useNow(everyMs = 30_000): Date {
  const [now, setNow] = useState(() => new Date())

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), everyMs)

    return () => window.clearInterval(timer)
  }, [everyMs])

  return now
}
