// @vitest-environment jsdom
// The log tab: one day on her clock as numbers, her summary and a timed line for
// each thing that happened, worded with the conversation's own labels; each
// line opens what it is about, and the arrows walk from day to day.
import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import type { DayLog, JobSummary } from '../api'
import { $detailStack } from '../detail/store'
import { setEmployeeTimeZone } from '../format'
import { zhHant as text } from '../messages/zh-hant'

import { LogTab } from './log-tab'

const asked: (null | string)[] = []
let shown: DayLog | undefined

// The records in these tests were kept on a Hong Kong clock.
setEmployeeTimeZone('Asia/Hong_Kong')

vi.mock('../api', () => ({
  useDayLog: (day: null | string) => {
    asked.push(day)

    return { data: shown, isError: false }
  }
}))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: 'zh-hant' })
}))

const job = (over: Partial<JobSummary> = {}): JobSummary => ({
  id: 't_1',
  title: '調研 Acme',
  titled: true,
  skill: 'research-company',
  status: 'done',
  company: { id: 7, name: 'Acme Ltd', slug: 'acme' },
  created_at: '2026-12-05T09:10:00+08:00',
  finished_at: '2026-12-05T09:30:00+08:00',
  duration_ms: 1_200_000,
  note: null,
  ...over
})

const log = (over: Partial<DayLog> = {}): DayLog => ({
  day: '2026-12-05',
  today: true,
  previous: '2026-12-04',
  next: null,
  numbers: {
    companies_found: 2,
    researched: 1,
    emails_first: 3,
    emails_follow_up: 1,
    replies: 1,
    demos: 0,
    jobs_done: 4,
    jobs_stopped: 1
  },
  entries: [
    { at: '2026-12-05T01:00:00+08:00', kind: 'routine', count: 3, until: '2026-12-05T03:00:00+08:00' },
    { at: '2026-12-05T09:00:00+08:00', kind: 'boss', text: '請先跟進 Acme' },
    { at: '2026-12-05T09:10:00+08:00', kind: 'job', job: job({ status: 'running', finished_at: null }) },
    { at: '2026-12-05T09:30:00+08:00', kind: 'jobDone', job: job({ id: 't_2', status: 'lost' }) },
    {
      at: '2026-12-05T10:00:00+08:00',
      kind: 'sent',
      email: { id: 41, kind: 'first', subject: '合作提案' },
      company: { id: 7, name: 'Acme Ltd' }
    },
    {
      at: '2026-12-05T13:20:00+08:00',
      kind: 'reply',
      email: { id: 42, kind: 'reply', subject: 'Re: 合作提案' },
      company: { id: 7, name: 'Acme Ltd' }
    },
    { at: '2026-12-05T14:00:00+08:00', kind: 'followUp', count: 2, company: null }
  ],
  summary: null,
  review_time: '18:00',
  ...over
})

const line = (container: HTMLElement, kind: string) =>
  container.querySelector<HTMLElement>(`[data-product-log-entry="${kind}"]`)!

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-05T12:00:00+08:00'))
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  asked.length = 0
  shown = undefined
  $detailStack.set([])
})

describe('the log tab', () => {
  it('names the day, adds up the emails and words every line with the conversation labels', () => {
    shown = log()
    const { container, getByText } = render(<LogTab />)

    expect(getByText(text.log.today)).toBeTruthy()
    expect(container.querySelector('[data-product-log-numbers]')?.textContent).toContain(`${text.top.emailed}4`)
    expect(line(container, 'boss').textContent).toContain(`${text.event.boss}請先跟進 Acme`)
    expect(line(container, 'job').textContent).toContain(`${text.log.job}調研 Acme`)
    expect(line(container, 'jobDone').textContent).toContain(text.event.blocked)
    expect(line(container, 'sent').textContent).toContain(`${text.log.sent.first}Acme Ltd · 合作提案`)
    expect(line(container, 'reply').textContent).toContain(text.event.reply)
    expect(line(container, 'routine').textContent).toBe(`01:00${text.event.routine}3 次，至 03:00`)
    expect(line(container, 'followUp').textContent).toContain('2 項日程到期')
    expect(getByText('今日的總結會在 18:00 寫好。')).toBeTruthy()
  })

  it('opens what a line is about, and leaves a line about nothing to open as plain text', () => {
    shown = log()
    const { container } = render(<LogTab />)

    fireEvent.click(line(container, 'reply').querySelector('button')!)
    expect($detailStack.get()).toEqual([{ kind: 'email', id: 42 }])

    fireEvent.click(line(container, 'jobDone').querySelector('button')!)
    expect($detailStack.get()).toEqual([{ kind: 'job', id: 't_2' }])

    expect(line(container, 'boss').querySelector('button')).toBeNull()
  })

  it('shows her summary with a way to read it in full', () => {
    shown = log({
      summary: {
        id: 9,
        kind: 'daily',
        title: '今日總結：一封回信',
        body: '## 今天\n- **Acme** 回信了\n- 見 [網站](https://acme.example)',
        created_at: '2026-12-05T18:00:00+08:00'
      }
    })

    const { container, getByText } = render(<LogTab />)
    const summary = container.querySelector('[data-product-log-summary]')!

    expect(summary.textContent).toContain('今日總結：一封回信')
    expect(summary.textContent).toContain('Acme 回信了')
    expect(summary.textContent).not.toContain('**')
    fireEvent.click(getByText(text.log.readAll))
    expect($detailStack.get()).toEqual([{ kind: 'report', id: 9 }])
  })

  it('walks to the day before, and back onto today follows today again', () => {
    shown = log()
    const { getByLabelText, rerender } = render(<LogTab />)

    expect((getByLabelText(text.log.next) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(getByLabelText(text.log.previous))
    expect(asked.at(-1)).toBe('2026-12-04')

    shown = log({ day: '2026-12-04', today: false, previous: null, next: '2026-12-05' })
    rerender(<LogTab />)
    expect((getByLabelText(text.log.previous) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(getByLabelText(text.log.next))
    expect(asked.at(-1)).toBeNull()
  })
})
