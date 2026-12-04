// Codes from the employee's records turned into what the boss reads.

import type { Board, JobSummary } from './api'
import { fill, label, type ProductText } from './messages'

export type JobState = 'done' | 'incomplete' | 'running'

export function jobState(job: Pick<JobSummary, 'status'>): JobState {
  if (job.status === 'running') {
    return 'running'
  }

  return job.status === 'done' ? 'done' : 'incomplete'
}

/** Why a job did not complete, in the boss's words (never the stored technical note). */
export function jobReason(text: ProductText, job: Pick<JobSummary, 'status'>): string {
  return job.status === 'partial' || job.status === 'failed' || job.status === 'lost' ? text.jobReason[job.status] : ''
}

/** The short name of a job: what kind of work, for whom; otherwise the first clause of its goal. */
export function jobTitle(text: ProductText, job: JobSummary): string {
  const skill = job.skill ? label(text.skill, job.skill) : ''

  if (skill && job.company?.name) {
    return `${skill}：${job.company.name}`
  }

  return job.title || skill
}

// The seven kinds of thing that set her to work, from the ten the system sends.
const EVENT_DOING: Record<string, keyof ProductText['top']['doing']> = {
  reply: 'reply',
  agenda_due: 'followUp',
  worker_problem: 'blocked',
  daily_review: 'dailyReview',
  boss_followup: 'boss',
  steer_resume: 'boss',
  idle: 'routine',
  missing_next_step: 'routine',
  prospects_low: 'routine',
  onboarding: 'routine'
}

export function doingLabel(text: ProductText, doing: NonNullable<Board['doing']>): string {
  if (doing.origin === 'boss') {
    return text.top.doing.boss
  }

  if (doing.origin === 'worker_result') {
    return text.top.doing.workDone
  }

  return text.top.doing[EVENT_DOING[doing.event_kind ?? ''] ?? 'other']
}

export type EmployeeStatus = 'offline' | 'standby' | 'working'

export function employeeStatus(board: Board | undefined, failed: boolean): EmployeeStatus {
  if (failed || (board && !board.alive)) {
    return 'offline'
  }

  return board && (board.doing || board.running.length > 0) ? 'working' : 'standby'
}

/** One line for what she is doing right now. */
export function statusLine(text: ProductText, board: Board | undefined, failed: boolean): string {
  const status = employeeStatus(board, failed)

  if (status === 'offline') {
    return text.top.offline
  }

  if (!board) {
    return ''
  }

  const parts = [
    board.doing ? doingLabel(text, board.doing) : '',
    board.running.length > 0 ? fill(text.top.jobs, { n: board.running.length }) : ''
  ].filter(Boolean)

  if (parts.length > 0) {
    return parts.join(' · ')
  }

  return board.capped ? text.top.capped : text.top.standby
}

/**
 * Records written before the wording rules sometimes name the tool that was
 * used (「web_search「…」」). The boss is shown the plain word for it.
 */
export function plainWords(text: ProductText, value: null | string | undefined): string {
  return (value ?? '').replace(/\bweb_search\b\s*/g, text.customer.webSearch)
}
