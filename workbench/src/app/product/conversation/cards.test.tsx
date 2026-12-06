// @vitest-environment jsdom
// The two cards the product adds to the conversation show the stored record:
// a report with its kind and where it leads, a question with its four parts.
import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import type { Decision, JobSummary, Report } from '../api'
import { $detailStack } from '../detail/store'
import { setEmployeeTimeZone } from '../format'
import { zhHant as text } from '../messages/zh-hant'

import { DecisionDirective, JobDirective, ReportDirective } from './cards'

const stored: { card?: JobSummary; decision?: Decision; job?: JobSummary | null; report?: Report } = {}

// The records in these tests were kept on a Hong Kong clock.
setEmployeeTimeZone('Asia/Hong_Kong')

vi.mock('../api', () => ({
  useDecision: () => ({ data: stored.decision, isError: !stored.decision }),
  useJobCard: () => ({ data: stored.card, isError: !stored.card }),
  useReport: () => ({ data: stored.report ? { job: stored.job ?? null, report: stored.report } : undefined, isError: !stored.report })
}))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: 'zh-hant' })
}))

vi.mock('../detail/parts', () => ({ Formatted: ({ text: body }: { text: string }) => <div>{body}</div> }))

afterEach(() => {
  cleanup()
  stored.card = undefined
  stored.decision = undefined
  stored.report = undefined
  stored.job = undefined
  $detailStack.set([])
})

const decision = (over: Partial<Decision> = {}): Decision => ({
  id: 2,
  title: '演示前要不要定月費',
  detail: '對方問月費，並提出下週二 15:00 線上見面。',
  company_id: 3,
  company_name: 'Echo Acoustics Ltd',
  options: ['先不定價', '你給一個月費數字'],
  recommendation: '先不定價，對方未提預算。',
  deadline: '2099-12-07T18:00+08:00',
  default_action: '演示只講方案結構，不報數字。',
  status: 'pending',
  answer: null,
  created_at: '2026-12-04T21:01:00+08:00',
  ...over
})

describe('question card', () => {
  it('shows the options, her recommendation, the deadline and what she does if nobody answers', () => {
    stored.decision = decision()

    const { container, getByText } = render(<DecisionDirective attrs={{ id: '2' }} />)

    expect(getByText(text.report.question)).toBeTruthy()
    expect(getByText('演示前要不要定月費')).toBeTruthy()
    expect(getByText('先不定價')).toBeTruthy()
    expect(getByText('你給一個月費數字')).toBeTruthy()
    expect(getByText('先不定價，對方未提預算。')).toBeTruthy()
    expect(getByText('演示只講方案結構，不報數字。')).toBeTruthy()
    expect(container.textContent).toContain('2099年12月7日 18:00')
    expect(container.textContent).not.toContain(text.decisions.overdue)
    expect(getByText(text.report.inPanel)).toBeTruthy()
  })

  it('marks a question whose deadline has passed, and shows the decision once it is made', () => {
    stored.decision = decision({ deadline: '2020-01-01T09:00+08:00' })
    expect(render(<DecisionDirective attrs={{ id: '2' }} />).container.textContent).toContain(text.decisions.overdue)
    cleanup()

    stored.decision = decision({ status: 'resolved', answer: '先不定價' })

    const { container } = render(<DecisionDirective attrs={{ id: '2' }} />)

    expect(container.textContent).toContain(`${text.decisions.resolved}：先不定價`)
    expect(container.textContent).not.toContain(text.report.inPanel)
  })

  it('says so when the record is gone, and shows nothing for a directive without a number', () => {
    expect(render(<DecisionDirective attrs={{ id: '9' }} />).container.textContent).toBe(text.report.missing)
    cleanup()
    expect(render(<DecisionDirective attrs={{}} />).container.textContent).toBe('')
  })
})

describe('report card', () => {
  it('shows what kind of report it is and opens the work and the customer it is about', () => {
    stored.report = {
      id: 1,
      kind: 'completion',
      title: '找到三家潛在客戶',
      body: '三家都核實過官網。',
      company_id: 3,
      company_name: 'Echo Acoustics Ltd',
      work_order_id: 't_1',
      created_at: '2026-12-04T21:05:00+08:00'
    }
    stored.job = {
      id: 't_1',
      title: '找潛在客戶',
      skill: null,
      status: 'done',
      company: null,
      created_at: '2026-12-04T20:00:00+08:00',
      finished_at: '2026-12-04T21:00:00+08:00',
      duration_ms: 3_600_000,
      note: null
    }

    const { getByText } = render(<ReportDirective attrs={{ id: '1' }} />)

    expect(getByText(text.report.kind.completion)).toBeTruthy()
    expect(getByText('找到三家潛在客戶')).toBeTruthy()
    expect(getByText('三家都核實過官網。')).toBeTruthy()

    fireEvent.click(getByText(text.report.openJob))
    expect($detailStack.get()).toEqual([{ kind: 'job', id: 't_1' }])

    fireEvent.click(getByText('Echo Acoustics Ltd'))
    expect($detailStack.get()).toEqual([{ kind: 'customer', id: 3 }])
  })
})

describe('job card', () => {
  const card = (over: Partial<JobSummary> = {}): JobSummary => ({
    id: 't_1',
    title: '調研艾克貿易',
    titled: true,
    skill: 'research-company',
    status: 'running',
    company: { id: 3, name: '艾克貿易', slug: 'acme-trading' },
    created_at: new Date(Date.now() - 3 * 60_000).toISOString(),
    finished_at: null,
    duration_ms: null,
    note: null,
    doing: { at: new Date().toISOString(), purpose: '查這家公司近期有沒有招聘銷售' },
    ...over
  })

  it('shows the name she gave the job, what it is doing now and for how long, and opens the job', () => {
    stored.card = card()

    const { container, getByRole, getByText } = render(<JobDirective attrs={{ id: 't_1' }} />)

    expect(getByText('調研艾克貿易')).toBeTruthy()
    expect(getByText('查這家公司近期有沒有招聘銷售')).toBeTruthy()
    expect(container.textContent).toContain('已進行 3 分鐘')

    fireEvent.click(getByRole('button'))
    expect($detailStack.get()).toEqual([{ kind: 'job', id: 't_1' }])
  })

  it('says how a finished job ended, and why when it did not complete', () => {
    stored.card = card({ status: 'done', duration_ms: 240_000, doing: null })
    expect(render(<JobDirective attrs={{ id: 't_1' }} />).container.textContent).toContain('已完成 · 用時 4 分鐘')
    cleanup()

    stored.card = card({ status: 'failed', reason: 'stopped_early', doing: null })

    const { container } = render(<JobDirective attrs={{ id: 't_1' }} />)

    expect(container.textContent).toContain(`${text.jobStatus.incomplete} · ${text.jobReason.stopped_early}`)
    expect(container.textContent).not.toContain('查這家公司')
  })
})
