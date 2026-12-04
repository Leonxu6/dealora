// @vitest-environment jsdom
// The one-line rows for what reaches the conversation without the boss typing
// it: which of the seven kinds of event it was and about whom, and which job a
// returned result belongs to. A click opens the customer or the job.
import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import type { JobSummary } from '../api'
import { $detailStack } from '../detail/store'
import { zhHant as text } from '../messages/zh-hant'

import type { EventInfo } from './events'
import { EventNotice, ResultNotice, TurnFailedNote } from './notices'

const stored: { event?: EventInfo | null; job?: JobSummary } = {}

vi.mock('../api', () => ({
  useJobCard: () => ({ data: stored.job, isError: !stored.job })
}))

vi.mock('./events', async original => ({
  ...(await original<Record<string, unknown>>()),
  useEventInfo: () => ({ data: stored.event })
}))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: 'zh-hant' })
}))

afterEach(() => {
  cleanup()
  stored.event = undefined
  stored.job = undefined
  $detailStack.set([])
})

const DELIVERED = '【事件 #31｜客户回信】（系统送达，不是老板的话）\nVincent 回信了：下週二 15:00 可以。'

const job = (over: Partial<JobSummary> = {}): JobSummary => ({
  id: 't_a0dda1a7',
  title: '調研艾克貿易',
  titled: true,
  skill: 'research-company',
  status: 'done',
  company: { id: 77, name: '艾克貿易', slug: 'acme-trading' },
  created_at: '2026-12-04T10:00:00+08:00',
  finished_at: '2026-12-04T10:06:00+08:00',
  duration_ms: 360_000,
  note: null,
  ...over
})

describe('a delivered event', () => {
  it('says what it was from its header before the backend has answered, and nothing of the stored text', () => {
    const { container, getByText } = render(<EventNotice text={DELIVERED} />)

    expect(getByText(text.event.reply)).toBeTruthy()
    expect(container.textContent).not.toMatch(/事件|#31|系统送达|Vincent/)
    expect(container.querySelector('button')).toBeNull()
  })

  it('names the customer and opens them on a click once the backend has answered', () => {
    stored.event = { kind: 'reply', created_at: '2026-12-04T21:00:00+08:00', company: { id: 5, name: 'Northstar' } }

    const { container, getByText } = render(<EventNotice text={DELIVERED} />)

    expect(getByText(text.event.reply)).toBeTruthy()
    expect(getByText('Northstar')).toBeTruthy()
    fireEvent.click(container.querySelector('button')!)
    expect($detailStack.get().at(-1)).toEqual({ kind: 'customer', id: 5 })
  })

  it('folds the routine kinds into one label', () => {
    stored.event = { kind: 'prospects_low', created_at: '2026-12-04T22:00:00+08:00', company: null }

    const { getByText } = render(<EventNotice text="【事件 #22｜客户不够】（系统送达，不是老板的话）" />)

    expect(getByText(text.event.routine)).toBeTruthy()
  })
})

describe('a returned result', () => {
  const RESULT = 'Subagent Task Completed: [派工单 t_a0dda1a7] 調研艾克貿易 Acme（id=77）\n--- RESULT ---\n……'

  it('names the job by the title she gave it and opens it on a click', () => {
    stored.job = job()

    const { container, getByText } = render(<ResultNotice text={RESULT} />)

    expect(getByText(text.event.workDone)).toBeTruthy()
    expect(getByText('調研艾克貿易')).toBeTruthy()
    expect(container.textContent).not.toMatch(/Subagent|派工单|t_a0dda1a7|id=77/)
    fireEvent.click(container.querySelector('button')!)
    expect($detailStack.get().at(-1)).toEqual({ kind: 'job', id: 't_a0dda1a7' })
  })

  it('says the work is held up when the job did not complete', () => {
    stored.job = job({ status: 'failed', reason: 'stopped_early' })

    expect(render(<ResultNotice text={RESULT} />).getByText(text.event.blocked)).toBeTruthy()
  })

  it('still says work came back when the job cannot be told', () => {
    const { container, getByText } = render(<ResultNotice text="Subagent Task Completed: something" />)

    expect(getByText(text.event.workDone)).toBeTruthy()
    expect(container.textContent).not.toMatch(/Subagent/)
  })
})

describe('a turn that failed', () => {
  it('is one plain line, without the error', () => {
    const { container } = render(<TurnFailedNote />)

    expect(container.textContent).toBe(text.conversation.failed)
  })
})
