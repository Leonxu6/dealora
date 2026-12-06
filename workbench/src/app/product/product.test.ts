import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { Board, JobSummary } from './api'
import { bossWords, eventLabel, resultJobId, systemEventId } from './conversation/events'
import { boundedLinks, employeeDay, isPast, pageLabel, setEmployeeTimeZone, since, span, when, zoneName } from './format'
import {
  byUrgency,
  doingLabel,
  employeeStatus,
  jobReason,
  jobState,
  jobTitle,
  plainWords,
  statusLine
} from './labels'
import { fill, label, productText } from './messages'
import { en } from './messages/en'
import { zh } from './messages/zh'
import { zhHant } from './messages/zh-hant'

const text = zhHant

const job = (over: Partial<JobSummary> = {}): JobSummary => ({
  id: 't_1',
  title: '調研 Acme（貿易）',
  skill: 'research-company',
  status: 'done',
  company: { id: 1, name: 'Acme Ltd', slug: 'acme-ltd' },
  created_at: '2026-12-04T10:00:00+08:00',
  finished_at: '2026-12-04T10:02:00+08:00',
  duration_ms: 120_000,
  note: null,
  ...over
})

const board = (over: Partial<Board> = {}): Board => ({
  now: '2026-12-04T10:00:00+08:00',
  timezone: 'Asia/Hong_Kong',
  employee: 'dora',
  alive: true,
  doing: null,
  capped: false,
  today: { companies_found: 0, researched: 0, emails_first: 0, emails_follow_up: 0, replies: 0, demos: 0 },
  unhandled_emails: 0,
  decisions: [],
  boss_questions: [],
  running: [],
  upcoming: [],
  recent: [],
  ...over
})

const shape = (value: unknown): unknown =>
  value && typeof value === 'object'
    ? Object.fromEntries(
        Object.entries(value)
          .sort(([a], [b]) => a.localeCompare(b))
          .map(([key, inner]) => [key, shape(inner)])
      )
    : typeof value

describe('product wording', () => {
  it('has the same entries and placeholders in every language', () => {
    expect(shape(zh)).toEqual(shape(zhHant))
    expect(shape(en)).toEqual(shape(zhHant))

    const placeholders = (value: unknown): unknown =>
      typeof value === 'string'
        ? [...value.matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort()
        : Object.fromEntries(Object.entries(value as object).map(([key, inner]) => [key, placeholders(inner)]))

    expect(placeholders(zh)).toEqual(placeholders(zhHant))
    expect(placeholders(en)).toEqual(placeholders(zhHant))
  })

  it('never names the software it is built on', () => {
    for (const catalog of [zhHant, zh, en]) {
      expect(JSON.stringify(catalog)).not.toMatch(/hermes/i)
    }
  })

  it('falls back to Traditional Chinese for a language the product does not offer', () => {
    expect(productText('fr')).toBe(zhHant)
    expect(productText('en')).toBe(en)
  })

  it('fills placeholders and tidies a sentence whose value is missing', () => {
    expect(fill(text.action.search, { target: 'Acme 招聘' })).toBe('搜尋「Acme 招聘」')
    expect(fill(text.action.customer_read, { company: null })).toBe('查看客戶資料')
    expect(fill(text.action.email_send, { target: '' })).toBe('發出郵件')
    // A colon that is part of the sentence stays when nothing is missing.
    expect(fill(text.decisions.answerPrefix, { title: '價格' })).toBe('關於「價格」：')
    expect(label(text.stage, 'emailed')).toBe('已發信')
    expect(label(text.stage, 'brand_new_code')).toBe('brand_new_code')
    expect(label(text.stage, null)).toBe('')
  })
})

describe('labels', () => {
  it('names a job by kind of work and customer, else by its goal', () => {
    expect(jobTitle(text, job())).toBe('調研：Acme Ltd')
    expect(jobTitle(text, job({ company: null }))).toBe('調研 Acme（貿易）')
    expect(jobTitle(text, job({ skill: null, title: '做五家名單' }))).toBe('做五家名單')
  })

  it('shows three job states and gives a plain reason for an incomplete one', () => {
    expect(jobState(job({ status: 'running' }))).toBe('running')
    expect(jobState(job({ status: 'done' }))).toBe('done')

    for (const status of ['partial', 'failed', 'lost'] as const) {
      expect(jobState(job({ status }))).toBe('incomplete')
      expect(jobReason(text, job({ status }))).not.toBe('')
    }

    expect(jobReason(text, job({ status: 'lost', note: '网关重启时它还在跑，已中断' }))).toBe('系統重新啟動時中斷')
    expect(jobReason(text, job())).toBe('')
  })

  it('uses the name she gave a job, and the reason recorded for one that did not complete', () => {
    expect(jobTitle(text, job({ title: '替 Brightway 找五家潛在客戶', titled: true }))).toBe('替 Brightway 找五家潛在客戶')
    expect(jobReason(text, job({ status: 'failed', reason: 'stopped_early' }))).toBe(text.jobReason.stopped_early)
    expect(jobReason(text, job({ status: 'lost', reason: 'restart' }))).toBe(text.jobReason.restart)
    expect(jobReason(text, job({ status: 'failed', reason: 'something_new' }))).toBe(text.jobReason.failed)
    expect(jobReason(text, job({ status: 'done', reason: 'stopped_early' }))).toBe('')
  })

  it('puts the question with the nearest deadline first, then the ones without a deadline', () => {
    const asked = [
      { id: 'no deadline, older', created_at: '2026-12-01T09:00:00+08:00', deadline: null },
      { id: 'due later', created_at: '2026-12-03T09:00:00+08:00', deadline: '2026-12-06T18:00:00+08:00' },
      { id: 'due first', created_at: '2026-12-04T09:00:00+08:00', deadline: '2026-12-05T02:00:00+00:00' },
      { id: 'no deadline, newer', created_at: '2026-12-02T09:00:00+08:00', deadline: null }
    ]

    expect([...asked].sort(byUrgency).map(item => item.id)).toEqual([
      'due first',
      'due later',
      'no deadline, older',
      'no deadline, newer'
    ])
  })

  it('shows the plain word where an old record names a tool', () => {
    expect(plainWords(text, 'web_search「香港 檢測化驗所」+ 官網')).toBe('網頁搜尋「香港 檢測化驗所」+ 官網')
    expect(plainWords(text, 'HKRCA 会员名录 + 官网项目页')).toBe('HKRCA 会员名录 + 官网项目页')
    expect(plainWords(text, null)).toBe('')
  })

  it('folds the ten system events into the seven things the boss is told', () => {
    const doing = (origin: string, event_kind: null | string = null) =>
      doingLabel(text, { origin, event_kind, since: '2026-12-04T10:00:00+08:00' })

    expect(doing('boss')).toBe(text.top.doing.boss)
    expect(doing('worker_result')).toBe(text.top.doing.workDone)
    expect(doing('event', 'reply')).toBe(text.top.doing.reply)
    expect(doing('event', 'agenda_due')).toBe(text.top.doing.followUp)
    expect(doing('event', 'worker_problem')).toBe(text.top.doing.blocked)
    expect(doing('event', 'daily_review')).toBe(text.top.doing.dailyReview)
    expect(doing('event', 'boss_followup')).toBe(text.top.doing.boss)

    for (const kind of ['idle', 'missing_next_step', 'prospects_low', 'onboarding']) {
      expect(doing('event', kind)).toBe(text.top.doing.routine)
    }

    expect(doing('event', 'something_new')).toBe(text.top.doing.other)
  })

  it('says what she is doing in one line, and that she is offline when she cannot be reached', () => {
    expect(employeeStatus(undefined, true)).toBe('offline')
    expect(employeeStatus(board({ alive: false }), false)).toBe('offline')
    expect(statusLine(text, board({ alive: false }), false)).toBe('Dora 目前離線')
    expect(statusLine(text, undefined, true)).toBe('Dora 目前離線')
    expect(statusLine(text, undefined, false)).toBe('')
    expect(statusLine(text, board(), false)).toBe('待命中')
    expect(statusLine(text, board({ capped: true }), false)).toBe(text.top.capped)

    const busy = board({
      doing: { origin: 'event', event_kind: 'reply', since: '2026-12-04T10:00:00+08:00' },
      running: [job({ status: 'running' }), job({ id: 't_2', status: 'running' })]
    })

    expect(employeeStatus(busy, false)).toBe('working')
    expect(statusLine(text, busy, false)).toBe('正在處理客戶回信 · 同時進行 2 項工作')
  })
})

describe('times', () => {
  const now = new Date('2026-12-04T15:30:00+08:00')

  beforeEach(() => setEmployeeTimeZone('Asia/Hong_Kong'))
  afterEach(() => setEmployeeTimeZone('Asia/Hong_Kong'))

  it('reads a time against today, on the employee\'s clock', () => {
    expect(when(text, '2026-12-04T14:05:00+08:00', now)).toBe('今日 14:05')
    expect(when(text, '2026-12-03T23:55:00+08:00', now)).toBe('昨日 23:55')
    expect(when(text, '2026-12-05T09:30:00+08:00', now)).toBe('明日 09:30')
    expect(when(text, '2026-11-29T08:00:00+08:00', now)).toBe('11月29日 08:00')
    expect(when(text, '2025-12-31T08:00:00+08:00', now)).toBe('2025年12月31日 08:00')
    // Stored in another offset, still shown on her clock.
    expect(when(text, '2026-12-04T03:42:50-08:00', now)).toBe('今日 19:42')
    expect(when(en, '2026-12-03T23:55:00+08:00', now)).toBe('Yesterday 23:55')
    expect(when(en, '2026-11-29T08:00:00+08:00', now)).toBe('29 Nov 08:00')        // not 29/11: day and month read either way
    expect(when(en, '2025-12-31T08:00:00+08:00', now)).toBe('31 Dec 2025 08:00')
    expect(when(text, null, now)).toBe('')
    expect(when(text, 'not a time', now)).toBe('')
  })

  it('follows the employee to another time zone', () => {
    setEmployeeTimeZone('America/New_York')
    expect(when(text, '2026-12-04T14:05:00+08:00', now)).toBe('今日 01:05')
    expect(employeeDay(new Date('2026-12-04T03:00:00+08:00'))).toBe('2026-12-03')
    expect(zoneName('en', 'Asia/Singapore')).toMatch(/Singapore/)
    setEmployeeTimeZone('Mars/Olympus_Mons')
    expect(when(text, '2026-12-04T14:05:00+08:00', now)).toBe('今日 01:05')
  })

  it('gives a length of time in its largest whole unit', () => {
    expect(span(text, 45_000)).toBe('45 秒')
    expect(span(text, 12 * 60_000)).toBe('12 分鐘')
    expect(span(text, 3 * 3_600_000 + 59 * 60_000)).toBe('3 小時')
    expect(span(text, 50 * 3_600_000)).toBe('2 天')
    expect(since(text, '2026-12-04T13:30:00+08:00', now)).toBe('2 小時')
    expect(isPast('2026-12-04T15:00:00+08:00', now)).toBe(true)
    expect(isPast('2026-12-04T16:00:00+08:00', now)).toBe(false)
  })

  it('shortens a web address to the site and the page', () => {
    expect(pageLabel('https://www.itc.gov.hk/en/quality/hkas/doc/scopes/311.pdf')).toEqual({
      host: 'itc.gov.hk',
      path: '/en/quality/hkas/doc/scopes/311.pdf'
    })
    expect(pageLabel('https://lumenlab.example/')).toEqual({ host: 'lumenlab.example', path: '' })
    expect(pageLabel('not a url')).toEqual({ host: 'not a url', path: '' })
  })
})

describe('stored notes', () => {
  it('ends a web address where its Latin text ends, so it stays a working link', () => {
    expect(boundedLinks('官網 https://lumenlab.example｜公開郵箱 info@lumenlab.example')).toBe(
      '官網 <https://lumenlab.example>｜公開郵箱 info@lumenlab.example'
    )
    expect(boundedLinks('見 https://a.com/x。')).toBe('見 <https://a.com/x>。')
    expect(boundedLinks('（https://a.com/x)，之後')).toBe('（<https://a.com/x>)，之後')
    expect(boundedLinks('https://en.wikipedia.org/wiki/A_(b)，')).toBe('<https://en.wikipedia.org/wiki/A_(b)>，')
  })

  it('leaves alone an address that already ends cleanly, is already a link, or sits in code', () => {
    for (const text of [
      'https://a.com/x 之後',
      '[官網](https://a.com/x)，之後',
      '<https://a.com/x>，之後',
      '用 `https://a.com/x｜y` 抓取',
      '```\ncurl https://a.com/x｜y\n```'
    ]) {
      expect(boundedLinks(text)).toBe(text)
    }
  })
})

describe('what reaches her without the boss typing it', () => {
  it('recognises a delivered system event by its header and reads its number', () => {
    expect(systemEventId('【事件 #12｜客户回信】（系统送达，不是老板的话）\n「Acme」回信了')).toBe(12)
    expect(systemEventId('  【事件 #3｜空闲】')).toBe(3)
    expect(systemEventId('我想問一下【事件 #3｜空闲】是什麼')).toBeNull()
    expect(systemEventId('現在進度如何？')).toBeNull()
  })

  it('folds every kind of event into one of the seven labels', () => {
    expect(eventLabel('reply')).toBe('reply')
    expect(eventLabel('agenda_due')).toBe('followUp')
    expect(eventLabel('decision_due')).toBe('followUp')
    expect(eventLabel('worker_problem')).toBe('blocked')
    expect(eventLabel('daily_review')).toBe('dailyReview')
    expect(eventLabel('boss_followup')).toBe('boss')
    expect(eventLabel('prospects_low')).toBe('routine')
    expect(eventLabel('something_new')).toBe('routine')
    expect(eventLabel(null)).toBe('routine')
  })

  it('finds the job a returned result belongs to', () => {
    expect(resultJobId('Subagent Task Completed: [派工单 t_c473f6d0] 给 Blue Heron 写第一封信')).toBe('t_c473f6d0')
    expect(resultJobId('[ASYNC DELEGATION BATCH COMPLETE — deleg_45f752e8]')).toBeNull()
  })

  it('shows only what the boss typed for a message slipped in while she was busy', () => {
    const wrapped =
      '[OUT-OF-BAND USER MESSAGE — a direct message from the user, delivered once at this position]\n' +
      '順便查一下最後一封來信是哪天\n現在就回\n[/OUT-OF-BAND USER MESSAGE]'

    expect(bossWords(wrapped)).toBe('順便查一下最後一封來信是哪天\n現在就回')
    expect(bossWords('普通的一句話')).toBe('普通的一句話')
  })
})
