/**
 * Data layer for the Dealora workbench: the `dealora` agent plugin's RPC methods
 * (`plugin.dealora.*`), routed to the employee's profile on the host gateway.
 */

import { host, useQuery } from '@hermes/plugin-sdk'

/** The employee this workbench watches. One employee per workbench in phase 1. */
export const EMPLOYEE_PROFILE = 'dora'

export type Stage = 'new' | 'researched' | 'needs_contact' | 'emailed' | 'replied' | 'demo_booked' | 'closed'

export const STAGES: Stage[] = ['new', 'researched', 'needs_contact', 'emailed', 'replied', 'demo_booked', 'closed']

export const STAGE_LABEL: Record<Stage, string> = {
  new: '待调研',
  researched: '已调研',
  needs_contact: '待补联系方式',
  emailed: '已发信',
  replied: '已回复',
  demo_booked: '约到演示',
  closed: '结案'
}

export interface Overview {
  now: string
  prospects: Record<Stage, number>
  today: {
    companies_found: number
    researched: number
    emails_first: number
    emails_follow_up: number
    replies: number
    demos: number
  }
  unhandled_emails: number
  employee: string
  spend_today?: { usd: number; sessions: number } | null
}

export interface Company {
  id: number
  slug: string
  name: string
  website?: string | null
  industry?: string | null
  location?: string | null
  stage: Stage
  fit?: string | null
  need?: string | null
  evidence?: string | null
  source?: string | null
  contact_name?: string | null
  contact_role?: string | null
  contact_email?: string | null
  contact_source?: string | null
  do_not_contact?: number
  last_intent?: string | null
  close_reason?: string | null
  next_action?: string | null
  next_action_at?: string | null
  notes_path?: string | null
  created_at: string
  updated_at: string
}

export interface Email {
  id: number
  company_id: number
  company_name?: string
  company_slug?: string
  direction: 'in' | 'out'
  kind: 'first' | 'follow_up' | 'reply'
  from_addr: string
  to_addr: string
  subject: string
  body: string
  in_reply_to?: number | null
  status: string
  intent?: string | null
  created_at: string
}

export interface CompanyEvent {
  id: number
  ts: string
  kind: string
  detail?: Record<string, unknown> | null
}

export interface CompanyDetail {
  company: Company
  history: CompanyEvent[]
  emails: Email[]
  open_tasks: { card_id: string; kind: string; due_at?: string | null; status: string }[]
  notes: string | null
}

export interface Card {
  id: string
  title: string
  body?: string | null
  status: string
  priority: number
  created_at?: number | null
  started_at?: number | null
  completed_at?: number | null
  result?: string | null
  skills?: string[] | null
  consecutive_failures?: number
  last_failure_error?: string | null
  start_at?: string | null
  company?: { id: number; name: string; slug: string } | null
  kind?: string | null
  sessions: string[]
}

export interface ReasoningChunk {
  t: number
  d: string
  turn?: string
  i?: number
}

export interface EmployeeContext {
  soul: string | null
  memory: string | null
  user: string | null
  skills: { name: string; description: string; source: string }[]
  knowledge: { name: string; size: number }[]
}

export function call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  return host.requestProfile<T>(EMPLOYEE_PROFILE, `plugin.dealora.${method}`, params)
}

const key = (...parts: unknown[]) => ['dealora', EMPLOYEE_PROFILE, ...parts]

// Polling keeps phase 1 simple: the employee works in background processes the
// renderer has no socket to, so the workbench refreshes on a short timer.
export const useOverview = () =>
  useQuery({ queryKey: key('overview'), queryFn: () => call<Overview>('overview'), refetchInterval: 5_000 })

export const useTasks = () =>
  useQuery({
    queryKey: key('tasks'),
    queryFn: () => call<{ tasks: Card[] }>('tasks').then(r => r.tasks),
    refetchInterval: 3_000
  })

export const useCompanies = () =>
  useQuery({
    queryKey: key('companies'),
    queryFn: () => call<{ counts: Record<Stage, number>; companies: Company[] }>('companies'),
    refetchInterval: 8_000
  })

export const useCompany = (company: string | null) =>
  useQuery({
    enabled: Boolean(company),
    queryKey: key('company', company),
    queryFn: () => call<CompanyDetail>('company', { company }),
    refetchInterval: 8_000
  })

export const useEmails = () =>
  useQuery({
    queryKey: key('emails'),
    queryFn: () => call<{ emails: Email[] }>('emails').then(r => r.emails),
    refetchInterval: 6_000
  })

export const useEmployeeContext = () =>
  useQuery({ queryKey: key('context'), queryFn: () => call<EmployeeContext>('context'), refetchInterval: 30_000 })

export const useCard = (cardId: string) => {
  const tasks = useTasks()

  return { ...tasks, data: tasks.data?.find(c => c.id === cardId) }
}

/** Open a card's worker session beside the main conversation (Desktop's own transcript view). */
export function openCardSession(card: Card): void {
  const sessionId = card.sessions[card.sessions.length - 1]

  if (!sessionId) {
    host.notify({ message: '这张卡还没有开始执行' })

    return
  }

  void host.openSession(sessionId, { intent: 'stack', profile: EMPLOYEE_PROFILE, tabTitle: card.title })
}

export const cardStatusLabel: Record<string, string> = {
  triage: '待整理',
  todo: '等前置',
  ready: '排队中',
  running: '进行中',
  blocked: '卡住了',
  review: '待审',
  done: '完成',
  archived: '已取消',
  scheduled: '定时'
}

export function hk(iso?: string | null): string {
  if (!iso) {
    return ''
  }

  const d = new Date(iso)

  if (Number.isNaN(d.getTime())) {
    return iso
  }

  return d.toLocaleString('zh-CN', {
    timeZone: 'Asia/Hong_Kong',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

export function ago(epochSeconds?: number | null): string {
  if (!epochSeconds) {
    return ''
  }

  return dur(Date.now() / 1000 - epochSeconds)
}

export function dur(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))

  if (s < 60) {
    return `${s} 秒`
  }

  if (s < 3600) {
    return `${Math.floor(s / 60)} 分钟`
  }

  if (s < 86400) {
    return `${Math.floor(s / 3600)} 小时`
  }

  return `${Math.floor(s / 86400)} 天`
}
