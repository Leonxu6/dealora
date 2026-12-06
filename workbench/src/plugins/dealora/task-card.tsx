/**
 * The inline sub-agent card: `::task{id="t_…"}` in an assistant message renders the
 * card the employee created; a click opens the worker's full transcript beside the
 * conversation, where its thinking is.
 */

import { cn, Codicon, DisclosureCaret, GlyphSpinner, type TranscriptDirectiveProps } from '@hermes/plugin-sdk'
import { useState } from 'react'

import {
  ago,
  cardStatusLabel,
  dur,
  epoch,
  localTime,
  openCardSession,
  resultText,
  useCard
} from './api'

const TONE: Record<string, string> = {
  running: 'var(--ui-accent, #6aa3ff)',
  ready: 'var(--ui-text-tertiary)',
  scheduled: '#b98cff',
  done: '#3fb950',
  blocked: '#e3b341',
  archived: 'var(--ui-text-quaternary)'
}

export function TaskCard({ cardId }: { cardId: string }) {
  const { data: card, isLoading } = useCard(cardId)
  const running = card?.status === 'running'
  const [open, setOpen] = useState(true)

  if (!card) {
    return (
      <div className="my-1 rounded-lg border border-(--ui-border-subtle,rgba(127,127,127,.2)) px-3 py-2 text-[0.75rem] text-(--ui-text-tertiary)">
        {isLoading ? '加载任务…' : `任务 ${cardId}`}
      </div>
    )
  }

  const status = card.status

  const timing =
    status === 'running'
      ? `已进行 ${ago(card.started_at)}`
      : status === 'scheduled' && card.start_at
        ? `${localTime(card.start_at)} 开始`
        : status === 'done' && card.started_at && card.completed_at
          ? `用时 ${dur(epoch(card.completed_at) - epoch(card.started_at))}`
          : ''

  return (
    <div className="my-1.5 overflow-hidden rounded-lg border border-(--ui-border-subtle,rgba(127,127,127,.22)) bg-(--ui-surface-raised,transparent)">
      <div className="flex items-center gap-2 px-3 py-2">
        <button
          aria-label={open ? '收起' : '展开'}
          className="grid size-4 shrink-0 place-items-center text-(--ui-text-tertiary)"
          onClick={() => setOpen(v => !v)}
          type="button"
        >
          <DisclosureCaret open={open} />
        </button>
        {running ? (
          <GlyphSpinner />
        ) : (
          <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: TONE[status] ?? TONE.ready }} />
        )}
        <button
          className="min-w-0 flex-1 truncate text-left text-[0.8125rem] font-medium text-foreground hover:underline"
          onClick={() => openCardSession(card)}
          type="button"
        >
          {card.title}
        </button>
        {card.company ? (
          <span className="shrink-0 truncate rounded px-1.5 py-0.5 text-[0.6875rem] text-(--ui-text-tertiary) ring-1 ring-(--ui-border-subtle,rgba(127,127,127,.25))">
            {card.company.name}
          </span>
        ) : null}
        <span className="shrink-0 text-[0.6875rem] tabular-nums text-(--ui-text-tertiary)">
          {cardStatusLabel[status] ?? status}
          {timing ? ` · ${timing}` : ''}
        </span>
        <button
          aria-label="打开完整过程"
          className="shrink-0 text-(--ui-text-tertiary) hover:text-foreground"
          onClick={() => openCardSession(card)}
          type="button"
        >
          <Codicon name="link-external" size="0.75rem" />
        </button>
      </div>
      {open ? (
        <div className="border-t border-(--ui-border-subtle,rgba(127,127,127,.15)) px-3 py-2 text-[0.75rem] leading-relaxed">
          {running ? (
            <div className="text-(--ui-text-quaternary)">正在进行，点标题看完整过程。</div>
          ) : resultText(card.result) ? (
            <div className="whitespace-pre-wrap text-(--ui-text-secondary,inherit)">{resultText(card.result)}</div>
          ) : (
            <div className={cn('text-(--ui-text-quaternary)')}>
              {status === 'scheduled' ? '等开始时间到了自动执行。' : status === 'ready' ? '排队中，空出位置就开始。' : '—'}
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}

export function TaskDirective({ attrs }: TranscriptDirectiveProps) {
  const id = attrs.id || attrs.task || ''

  return id ? <TaskCard cardId={id} /> : null
}
