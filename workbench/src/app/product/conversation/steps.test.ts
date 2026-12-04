import { describe, expect, it } from 'vitest'

import { AWAY_MS, markOnReturn } from '../last-visit'
import { zhHant } from '../messages/zh-hant'

import { systemEventKind } from './events'
import {
  actionCode,
  encodeRow,
  encodeRows,
  readsAsChinese,
  splitSteps,
  statedPurpose,
  type Step,
  stepKind,
  stepLine,
  unwrapCall
} from './steps'

const text = zhHant

const step = (id: string, over: Partial<Step> = {}): Step => ({
  id,
  action: 'other',
  purpose: '',
  state: 'ok',
  ...over
})

describe('a tool call as the boss reads it', () => {
  it('reads the tool a wrapped call really runs, from a list or from text', () => {
    const calls = [{ name: 'company_get', arguments: { company: 'acme', purpose: '確認這家公司的現況' } }]

    expect(unwrapCall('tool_call', { calls }).name).toBe('company_get')
    expect(unwrapCall('tool_call', { calls: JSON.stringify(calls) }).args.company).toBe('acme')
    expect(unwrapCall('tool_call', { calls: 'not json' }).name).toBe('tool_call')
    expect(unwrapCall('web_search', { query: 'x' })).toEqual({ name: 'web_search', args: { query: 'x' } })
  })

  it('takes the purpose from the call itself, or from the call it wraps', () => {
    expect(statedPurpose('web_search', { purpose: '  確認這家公司\n近期有沒有招聘銷售 ' })).toBe(
      '確認這家公司 近期有沒有招聘銷售'
    )
    expect(
      statedPurpose('tool_call', { calls: [{ name: 'email_send', arguments: { purpose: '把首封信發給對方' } }] })
    ).toBe('把首封信發給對方')
    expect(statedPurpose('web_search', { query: 'x' })).toBe('')
    expect(statedPurpose('web_search', null)).toBe('')
  })

  it('keeps plumbing, reports and questions out of the steps, and only two stock cards as cards', () => {
    expect(stepKind('tool_search', {})).toBe('hidden')
    expect(stepKind('report_to_boss', {})).toBe('hidden')
    expect(stepKind('tool_call', { calls: [{ name: 'decision_ask', arguments: {} }] })).toBe('hidden')
    expect(stepKind('todo', {})).toBe('hidden')
    expect(stepKind('clarify', {})).toBe('card')
    expect(stepKind('delegate_task', {})).toBe('step')
    expect(stepKind('write_file', {})).toBe('step')
    expect(stepKind('terminal', {})).toBe('step')
  })

  it('words a step by her purpose, else by the plain name of the action without its particulars', () => {
    expect(stepLine(step('a', { purpose: '確認對方的職位' }), text)).toBe('確認對方的職位')
    expect(stepLine(step('a', { action: actionCode('web_search', {}) }), text)).toBe('搜尋')
    expect(stepLine(step('a', { action: actionCode('email_send', {}) }), text)).toBe('發出郵件')
    expect(stepLine(step('a', { action: actionCode('never_heard_of_it', {}) }), text)).toBe(text.action.other)
  })

  it('never words a step with the command, the arguments or the tool name', () => {
    const line = stepLine(step('a', { action: actionCode('terminal', { command: 'curl https://example.com' }) }), text)

    expect(line).toBe(text.action.computer)
    expect(line).not.toMatch(/curl|terminal|https/)
  })
})

describe('a stretch of calls split into runs', () => {
  const row = (id: string, purpose = '') => encodeRow('step', step(id, { purpose }))

  it('folds consecutive steps into one run and lets a hidden call pass without breaking it', () => {
    const items = splitSteps(encodeRows([row('a', '第一步'), encodeRow('hidden'), row('b', '第二步')]))

    expect(items).toHaveLength(1)
    expect(items[0]).toMatchObject({ kind: 'run' })
    expect(items[0]!.kind === 'run' && items[0]!.steps.map(s => s.purpose)).toEqual(['第一步', '第二步'])
  })

  it('keeps a card in its place between two runs, by its position in the stretch', () => {
    const items = splitSteps(encodeRows([row('a'), encodeRow('card'), row('b'), row('c')]))

    expect(items.map(item => item.kind)).toEqual(['run', 'card', 'run'])
    expect(items[1]).toEqual({ kind: 'card', index: 1 })
    expect(items[2]!.kind === 'run' && items[2]!.steps.map(s => s.id)).toEqual(['b', 'c'])
  })

  it('leaves nothing for a stretch that is all plumbing', () => {
    expect(splitSteps(encodeRows([encodeRow('hidden'), encodeRow('hidden')]))).toEqual([])
  })

  it('carries the state of each step through', () => {
    const items = splitSteps(encodeRows([encodeRow('step', step('a', { state: 'failed' }))]))

    expect(items[0]!.kind === 'run' && items[0]!.steps[0]!.state).toBe('failed')
  })
})

describe('thinking the boss is offered to read', () => {
  it('is offered only when it reads as Chinese', () => {
    expect(readsAsChinese('老闆問的是進度，先查今天調研了幾家，再回覆。')).toBe(true)
    expect(readsAsChinese('The user asks about progress. Let me check company_list first.')).toBe(false)
    // Mostly tool names with Chinese in between: not something to hand the boss.
    expect(readsAsChinese('先查 company_list，再用 email_thread 看 Vincent 的回信。')).toBe(false)
    expect(readsAsChinese('先看 Vincent 最後一封來信是哪天寄的，再把原話摘給老闆。')).toBe(true)
    expect(readsAsChinese('ok')).toBe(false)
    expect(readsAsChinese('')).toBe(false)
  })
})

describe('what the system delivered', () => {
  it('reads the kind of an event from the label in its header', () => {
    expect(systemEventKind('【事件 #22｜客户不够】（系统送达，不是老板的话）\n可以发首封的公司只剩 0 家')).toBe(
      'prospects_low'
    )
    expect(systemEventKind('【事件 #7｜客户回信】（系统送达，不是老板的话）')).toBe('reply')
    expect(systemEventKind('【事件 #8｜子 agent 出问题】（系统送达，不是老板的话）')).toBe('worker_problem')
    expect(systemEventKind('【事件 #9｜没见过的】')).toBeNull()
    expect(systemEventKind('老闆的話')).toBeNull()
  })
})

describe('where the boss left off', () => {
  const now = Date.parse('2026-12-04T10:00:00+08:00')

  it('marks the last moment they were looking when they come back after a while', () => {
    expect(markOnReturn(now - AWAY_MS - 1, now)).toBe(now - AWAY_MS - 1)
  })

  it('marks nothing after a glance elsewhere, or on a first visit', () => {
    expect(markOnReturn(now - 60_000, now)).toBeNull()
    expect(markOnReturn(null, now)).toBeNull()
  })
})
