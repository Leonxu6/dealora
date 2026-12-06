/**
 * Data layer for the Dealora workbench: the `dealora` agent plugin's RPC methods
 * (`plugin.dealora.*`), routed to the employee's profile on the host gateway.
 */

import { host, type PluginProfileRoute, useQuery } from '@hermes/plugin-sdk'

/** The employee this workbench watches. One employee per workbench in phase 1. */
export const EMPLOYEE_PROFILE = 'dora'

export type EmployeeRoute = PluginProfileRoute | string

let knownRoute: EmployeeRoute | null = null
let findingRoute: Promise<EmployeeRoute> | null = null

/** Where the employee's requests go: the route the host lists for her profile.
 *  A bare profile name is taken only while the machine knows a single, local
 *  gateway; once it also knows another (the Mac app saves her gateway as a
 *  remote connection, and every browser on the machine reads that list), only
 *  a route reaches her. The name is the fallback where nothing is listed. */
export function employeeRoute(): Promise<EmployeeRoute> {
  if (knownRoute) {
    return Promise.resolve(knownRoute)
  }

  findingRoute ??= findEmployeeRoute().finally(() => {
    findingRoute = null
  })

  return findingRoute
}

async function findEmployeeRoute(): Promise<EmployeeRoute> {
  let routes: PluginProfileRoute[]

  try {
    routes = await host.profileRoutes()
  } catch {
    // No connection routing here: the name is the route.
    return EMPLOYEE_PROFILE
  }

  const route =
    routes.find(candidate => candidate.targetProfile === EMPLOYEE_PROFILE && candidate.primary) ??
    routes.find(candidate => candidate.targetProfile === EMPLOYEE_PROFILE)

  if (!route) {
    // Her profile is not listed yet: try the name and ask again next time.
    return EMPLOYEE_PROFILE
  }

  knownRoute = route

  return route
}

export type Stage =
  | 'new'
  | 'researched'
  | 'needs_contact'
  | 'emailed'
  | 'replied'
  | 'demo_booked'
  | 'parked'
  | 'closed'

export const STAGES: Stage[] = [
  'new',
  'researched',
  'needs_contact',
  'emailed',
  'replied',
  'demo_booked',
  'parked',
  'closed'
]

export const STAGE_LABEL: Record<Stage, string> = {
  new: '待调研',
  researched: '已调研',
  needs_contact: '待补联系方式',
  emailed: '已发信',
  replied: '已回复',
  demo_booked: '约到演示',
  parked: '暂时搁置',
  closed: '结案'
}

export interface ReasoningChunk {
  t: number
  d: string
  turn?: string
  i?: number
}

export interface Overview {
  now: string
  timezone?: string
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
  spend_today?: { usd: number; spent_cny?: number; cap_cny?: number; capped?: boolean } | null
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
  agenda?: { id: number; title: string; kind: string; due_at: string; status: string }[]
  notes: string | null
}

export interface Card {
  id: string
  title: string
  body?: string | null
  status: string
  priority: number
  created_at?: number | string | null
  started_at?: number | string | null
  completed_at?: number | string | null
  /** A work order's result is the sub-agent's structured answer; older cards carry plain text. */
  result?: Record<string, unknown> | string | null
  skills?: string[] | null
  consecutive_failures?: number
  last_failure_error?: string | null
  start_at?: string | null
  company?: { id: number; name: string; slug: string } | null
  kind?: string | null
  sessions: string[]
}

export interface EmployeeContext {
  soul: string | null
  memory: string | null
  user: string | null
  skills: { name: string; description: string; source: string }[]
  knowledge: { name: string; size: number }[]
}

export async function call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  return host.requestProfile<T>(await employeeRoute(), `plugin.dealora.${method}`, params)
}

const key = (...parts: unknown[]) => ['dealora', EMPLOYEE_PROFILE, ...parts]

// Polling keeps phase 1 simple: the employee works in background processes the
// renderer has no socket to, so the workbench refreshes on a short timer.
export const useOverview = () =>
  useQuery({
    queryKey: key('overview'),
    queryFn: () =>
      call<Overview>('overview').then(overview => {
        zone = overview.timezone || zone

        return overview
      }),
    refetchInterval: 5_000
  })

// The employee's time zone: the overview reports it, and the product shell keeps the last one
// it saw under this key. Without either, times show on the viewer's own clock.
let zone: string | undefined

function employeeZone(): string | undefined {
  if (zone) {
    return zone
  }

  try {
    return globalThis.localStorage?.getItem('dealora.timezone') ?? undefined
  } catch {
    return undefined
  }
}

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
/** Asks the product shell to show a job in its detail panel (the shell listens for it). */
export const OPEN_JOB_EVENT = 'dealora:open-job'

export function openCardSession(card: Card): void {
  // The product shell keeps the boss in the one conversation: a job opens as a
  // read-only view beside it, never as the sub-agent's own session.
  if (document.documentElement.hasAttribute('data-product-shell')) {
    window.dispatchEvent(new CustomEvent(OPEN_JOB_EVENT, { detail: { id: card.id } }))

    return
  }

  const sessionId = card.sessions[card.sessions.length - 1]

  if (!sessionId) {
    host.notify({ message: '这张卡还没有开始执行' })

    return
  }

  void employeeRoute().then(route =>
    host.openSession(sessionId, {
      intent: 'stack',
      profile: EMPLOYEE_PROFILE,
      ...(typeof route !== 'string' && route.mode === 'remote' ? { route } : {}),
      tabTitle: card.title
    })
  )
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

/** A stored time on the employee's clock: 「12/4 09:30」 */
export function localTime(iso?: string | null): string {
  if (!iso) {
    return ''
  }

  const d = new Date(iso)

  if (Number.isNaN(d.getTime())) {
    return iso
  }

  return d.toLocaleString('zh-CN', {
    timeZone: employeeZone(),
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

/** Seconds since the epoch, from either form the plugin has used for times (epoch seconds, ISO string). */
export function epoch(value?: number | string | null): number {
  if (!value) {
    return 0
  }

  if (typeof value === 'number') {
    return value
  }

  const ms = Date.parse(value)

  return Number.isNaN(ms) ? 0 : ms / 1000
}

export function ago(time?: number | string | null): string {
  const seconds = epoch(time)

  return seconds ? dur(Date.now() / 1000 - seconds) : ''
}

/** The readable part of a card's result. */
export function resultText(result: Card['result']): string {
  if (!result) {
    return ''
  }

  if (typeof result === 'string') {
    return result
  }

  return [result.found, result.did, result.next_step_suggestion]
    .filter((part): part is string => typeof part === 'string' && part.trim() !== '')
    .join('\n\n')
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
