// @vitest-environment jsdom
// A run of the employee's tool calls as the boss reads it: what each step was
// for, one line for a single step, one line that opens into the list for several.
import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import { zhHant as text } from '../messages/zh-hant'

import { StepRun } from './step-lines'
import type { Step } from './steps'

const asked: string[][] = []

vi.mock('@tanstack/react-query', () => ({
  useQuery: (options: { enabled?: boolean; queryKey: unknown[] }) => {
    if (options.enabled) {
      asked.push(String(options.queryKey.at(-1)).split(','))
    }

    return { data: undefined }
  }
}))

vi.mock('../api', () => ({ call: vi.fn(), EMPLOYEE_PROFILE: 'dora' }))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: 'zh-hant' })
}))

vi.mock('@/components/ui/fade-text', () => ({
  FadeText: ({ children }: { children: React.ReactNode }) => <span>{children}</span>
}))

vi.mock('@/components/ui/glyph-spinner', () => ({ GlyphSpinner: () => <span data-spinner="" /> }))

afterEach(() => {
  cleanup()
  asked.length = 0
})

const step = (id: string, over: Partial<Step> = {}): Step => ({ id, action: 'other', purpose: '', state: 'ok', ...over })

describe('a run of steps', () => {
  it('shows a single step as one line that does not open', () => {
    const { container, getByText } = render(
      <StepRun live={false} runKey="m:a" steps={[step('a', { purpose: '確認對方的職位' })]} />
    )

    expect(getByText('確認對方的職位')).toBeTruthy()
    expect(container.querySelector('button')).toBeNull()
  })

  it('folds several settled steps into one line naming them, and opens into the list', () => {
    const steps = [
      step('a', { purpose: '查客戶庫各階段數量' }),
      step('b', { purpose: '看有沒有未處理的回信' }),
      step('c', { action: 'agenda_read' })
    ]

    const { container, getByText } = render(<StepRun live={false} runKey="m:fold" steps={steps} />)

    expect(getByText('3 步')).toBeTruthy()
    expect(container.textContent).toContain('查客戶庫各階段數量、看有沒有未處理的回信、查看日程')
    expect(container.querySelectorAll('[data-product-step]')).toHaveLength(0)

    fireEvent.click(container.querySelector('button')!)
    expect(container.querySelectorAll('[data-product-step]')).toHaveLength(3)
  })

  it('shows what she is doing now while the run is live, and which step that is', () => {
    const steps = [step('a', { purpose: '查客戶庫各階段數量' }), step('b', { purpose: '確認日程', state: 'running' })]

    const { container, getByText } = render(<StepRun live runKey="m:live" steps={steps} />)

    expect(getByText('確認日程')).toBeTruthy()
    expect(getByText('第 2 步')).toBeTruthy()
    expect(container.textContent).not.toContain('查客戶庫各階段數量')
  })

  it('marks a step that did not succeed, and counts them on the folded line', () => {
    const steps = [step('a', { purpose: '打開對方官網', state: 'failed' }), step('b', { purpose: '改查公司註冊資料' })]

    const { container } = render(<StepRun live={false} runKey="m:failed" steps={steps} />)

    expect(container.textContent).toContain('1 步未成功')
    fireEvent.click(container.querySelector('button')!)
    expect(container.querySelector('[data-product-step="failed"]')?.textContent).toContain(text.steps.failed)
  })

  it('asks the backend only for the purposes the calls do not carry themselves', () => {
    render(
      <StepRun live runKey="m:ask" steps={[step('has', { purpose: '已經寫明目的' }), step('live-1'), step('live-2')]} />
    )

    expect(asked).toEqual([['live-1', 'live-2']])
  })
})
