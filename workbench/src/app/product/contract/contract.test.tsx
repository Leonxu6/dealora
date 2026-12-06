// @vitest-environment jsdom
// The board the employee's side really sends (board.json, which the plugin's own test checks
// its answer against: plugin/dealora/tests/test_contract.py) renders in the panels that read it.
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import type { Board } from '../api'
import { JobDirective } from '../conversation/cards'
import { employeeTimeZone, setEmployeeTimeZone } from '../format'
import { doingLabel } from '../labels'
import { zhHant as text } from '../messages/zh-hant'
import { jobMeta } from '../right-panel/tasks-tab'

import fixture from './board.json'

const board = fixture as Board

vi.mock('../api', async original => ({
  ...(await original<object>()),
  useJobCard: () => ({ data: board.running[0], isError: false })
}))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: 'zh-hant' })
}))

afterEach(cleanup)

describe('the board the plugin sends', () => {
  it('shows what a running job is doing, in its row and on its card', () => {
    const job = board.running[0]

    expect(jobMeta(text, job, new Date(job.created_at))).toContain(job.doing?.purpose)

    const { getByText } = render(<JobDirective attrs={{ id: job.id }} />)

    expect(getByText(job.doing!.purpose)).toBeTruthy()
  })

  it('names what she is busy with', () => {
    expect(doingLabel(text, board.doing!)).toBe(text.top.doing.boss)
  })

  it("puts the product's clocks on the employee's time zone", () => {
    setEmployeeTimeZone(board.timezone)

    expect(employeeTimeZone()).toBe(board.timezone)
  })
})
