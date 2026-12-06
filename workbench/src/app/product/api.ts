// What the product shell reads about the employee: the `dealora` agent
// plugin's read-only RPC methods, on the employee's own profile. Everything
// arrives as codes and stored text; wording happens in `../messages`.

import { useQuery, useQueryClient } from '@tanstack/react-query'

import { call, type Company, type Email, EMPLOYEE_PROFILE, employeeRoute, type Stage } from '@/plugins/dealora/api'

import { setEmployeeTimeZone } from './format'

export { call, type Company, type Email, EMPLOYEE_PROFILE, employeeRoute, type Stage }

export const PRODUCT_STAGES = [
  'new',
  'researched',
  'needs_contact',
  'emailed',
  'replied',
  'demo_booked',
  'parked',
  'closed'
] as const

export interface CompanyRef {
  id: number
  name: null | string
  slug: null | string
}

export type JobStatus = 'done' | 'failed' | 'lost' | 'partial' | 'running'

export interface JobSummary {
  id: string
  title: string
  /** True when the title is the name the employee gave the job herself. */
  titled?: boolean
  /** Why it did not complete, as a code. */
  reason?: null | string
  /** While it runs: the purpose of the step it took most recently. */
  doing?: { at: string; purpose: string } | null
  skill: null | string
  status: JobStatus
  company: CompanyRef | null
  created_at: string
  finished_at: null | string
  duration_ms: null | number
  note: null | string
}

export interface AgendaItem {
  id: number
  title: string
  note?: null | string
  kind: string
  due_at: string
  status: string
  recur?: null | string
  skill?: null | string
  company?: CompanyRef | null
  company_id?: null | number
  company_name?: null | string
}

export interface Decision {
  id: number
  title: string
  detail: null | string
  company_id: null | number
  company_name?: null | string
  company_slug?: null | string
  options: null | string[]
  recommendation?: null | string
  deadline?: null | string
  default_action?: null | string
  expired_event?: null | number
  status: string
  answer: null | string
  created_at: string
}

export type ReportKind = 'completion' | 'daily' | 'notice' | 'weekly'

export interface Report {
  id: number
  kind: ReportKind
  title: string
  body: string
  company_id: null | number
  company_name?: null | string
  work_order_id: null | string
  created_at: string
}

export interface BossQuestion {
  id: number
  question: string
  context: null | string
  created_at: string
}

export interface Board {
  now: string
  /** The employee's time zone (IANA): every time she stores is on it. */
  timezone: string
  employee: string
  alive: boolean
  doing: { origin: string; event_kind: null | string; since: string } | null
  capped: boolean
  today: {
    companies_found: number
    researched: number
    emails_first: number
    emails_follow_up: number
    replies: number
    demos: number
  }
  unhandled_emails: number
  decisions: Decision[]
  boss_questions: BossQuestion[]
  running: JobSummary[]
  upcoming: AgendaItem[]
  recent: JobSummary[]
}

export interface JobStep {
  kind: 'action' | 'note' | 'thought'
  at: null | string
  text?: string
  action?: string
  target?: null | string
  urls?: string[]
  company?: CompanyRef | null
  skill?: null | string
  purpose?: null | string
  ok?: boolean | null
}

export interface JobDetail {
  job: JobSummary
  goal: string
  brief: string
  result: Record<string, unknown> | null
  result_text: null | string
  steps: JobStep[]
  pages: string[]
  has_record: boolean
}

export interface EmailDetail {
  email: Email
  company: Company | null
  thread: Email[]
}

export interface CompanyHistoryEvent {
  id: number
  ts: string
  kind: string
  detail?: Record<string, unknown> | null
}

export interface CustomerDetail {
  company: Company
  history: CompanyHistoryEvent[]
  emails: Email[]
  notes: null | string
  agenda: AgendaItem[]
  jobs: JobSummary[]
  decisions: Decision[]
}

/** What happened in one Hong Kong day, as the log tab lists it. */
export interface DayLogEntry {
  at: string
  kind: 'boss' | 'followUp' | 'job' | 'jobDone' | 'question' | 'reply' | 'report' | 'routine' | 'sent' | 'settled'
  /** The boss's own words. */
  text?: string
  email?: { id: number; kind: string; subject: string }
  company?: { id: number; name: null | string } | null
  job?: JobSummary
  /** The job a report is about. */
  job_id?: null | string
  decision?: { id: number; status: string; title: string }
  report?: { id: number; kind: ReportKind; title: string }
  /** How many follow-ups fell due, or how many routine rounds were folded into this line. */
  count?: number
  /** The last of the folded routine rounds. */
  until?: string
}

export interface DayLog {
  day: string
  today: boolean
  previous: null | string
  next: null | string
  numbers: Board['today'] & { jobs_done: number; jobs_stopped: number }
  entries: DayLogEntry[]
  summary: Pick<Report, 'body' | 'created_at' | 'id' | 'kind' | 'title'> | null
  review_time: string
}

export interface ProductSettings {
  language: string
  languages: string[]
  review_time: string
  timezone: string
}

export interface Material {
  name: string
  title: string
  text: string
  updated_at: string
}

const key = (...parts: unknown[]) => ['dealora-product', EMPLOYEE_PROFILE, ...parts]

// The employee works in the gateway, away from this window, and nothing pushes
// her data here: each view refreshes on a short timer while it is mounted.
/** Answers that carry the employee's time zone put the product's clocks on it as they arrive. */
function withZone<T extends { timezone?: string }>(answer: T): T {
  setEmployeeTimeZone(answer.timezone)

  return answer
}

export const useBoard = () =>
  useQuery({ queryKey: key('board'), queryFn: () => call<Board>('board').then(withZone), refetchInterval: 4_000, retry: false })

export const useCustomers = (enabled = true) =>
  useQuery({
    enabled,
    queryKey: key('companies'),
    queryFn: () => call<{ counts: Record<string, number>; companies: Company[] }>('companies', { limit: 500 }),
    refetchInterval: 10_000
  })

export const useEmailList = (enabled = true) =>
  useQuery({
    enabled,
    queryKey: key('emails'),
    queryFn: () => call<{ emails: Email[] }>('emails', { limit: 300 }).then(r => r.emails),
    refetchInterval: 8_000
  })

export const useCustomer = (company: number | string) =>
  useQuery({
    queryKey: key('company', String(company)),
    queryFn: () => call<CustomerDetail>('company', { company }),
    refetchInterval: 10_000
  })

export const useEmail = (id: number) =>
  useQuery({ queryKey: key('email', id), queryFn: () => call<EmailDetail>('email', { id }), refetchInterval: 15_000 })

/** A running job's steps keep arriving: refresh fast while it runs, rarely once it has ended. */
export const useJob = (id: string) =>
  useQuery({
    queryKey: key('job', id),
    queryFn: () => call<JobDetail>('job', { id }),
    refetchInterval: query => (query.state.data?.job.status === 'running' ? 3_000 : 30_000)
  })

/** A job as its card in the conversation shows it: refreshed while it runs, settled once it ends. */
export const useJobCard = (id: string) =>
  useQuery({
    enabled: Boolean(id),
    queryKey: key('job-card', id),
    queryFn: () => call<{ job: JobSummary }>('job_card', { id }).then(r => r.job),
    // Follow it while it runs; a job that has ended, or that cannot be found, is not asked about again.
    refetchInterval: query =>
      query.state.status === 'error' || (query.state.data && query.state.data.status !== 'running') ? false : 4_000,
    retry: false
  })

export const useReport = (id: number) =>
  useQuery({
    queryKey: key('report', id),
    queryFn: () => call<{ job: JobSummary | null; report: Report }>('report', { id }),
    retry: false,
    staleTime: Infinity
  })

/** One question to the boss; it changes when the boss answers or the deadline passes. */
export const useDecision = (id: number) =>
  useQuery({
    queryKey: key('decision', id),
    queryFn: () => call<{ decision: Decision }>('decision', { id }).then(r => r.decision),
    refetchInterval: 15_000,
    retry: false
  })

/** One day of the log (`null` is today). Today keeps filling in; a past day is settled. */
export const useDayLog = (day: null | string) =>
  useQuery({
    queryKey: key('day-log', day ?? 'today'),
    queryFn: () => call<DayLog>('day_log', day ? { day } : {}),
    refetchInterval: query => (query.state.data?.today === false ? false : 15_000),
    retry: false
  })

// The settings live on the employee's side (she reads the language too); a
// slow refresh picks up a change made somewhere other than this window.
export const useSettings = () =>
  useQuery({
    queryKey: key('settings'),
    queryFn: () => call<ProductSettings>('settings').then(withZone),
    refetchInterval: 60_000
  })

/** Change a setting; the stored settings come back and replace the cached ones. */
export function useSaveSettings(): (patch: Partial<Pick<ProductSettings, 'language' | 'review_time'>>) => Promise<ProductSettings> {
  const client = useQueryClient()

  return async patch => {
    const saved = await call<ProductSettings>('settings_set', patch)
    client.setQueryData(key('settings'), saved)
    void client.invalidateQueries({ queryKey: key('day-log') })

    return saved
  }
}

export const useMaterials = () =>
  useQuery({
    queryKey: key('materials'),
    queryFn: () => call<{ files: Material[] }>('materials').then(r => r.files),
    staleTime: 60_000
  })

export function useRefreshBoard(): () => void {
  const client = useQueryClient()

  return () => void client.invalidateQueries({ queryKey: key('board') })
}
