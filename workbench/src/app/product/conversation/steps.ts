// How the employee's tool calls read in the boss's conversation. Each call is
// one line saying what it was for (the purpose she wrote on the call), never
// the command, the arguments or the output. A stretch of calls folds into one
// line that opens into the list of purposes and nothing more.

import { fill, type ProductText } from '../messages'

export type StepState = 'failed' | 'ok' | 'running'

export interface Step {
  id: string
  /** What she wrote the call was for; empty when the call carries none. */
  purpose: string
  /** Wording to fall back on, as a code in the catalog's `action` group. */
  action: keyof ProductText['action']
  state: StepState
}

/** One stretch of the turn: a stock card kept as it is, or a run of steps. */
export type StepItem = { kind: 'card'; index: number } | { kind: 'run'; steps: Step[] }

// tool → wording code. Mirrors the list the backend uses for a job's stored steps.
const ACTIONS: Record<string, keyof ProductText['action']> = {
  web_search: 'search',
  web_extract: 'read_page',
  browser_exec: 'browse',
  vision_analyze: 'look_image',
  terminal: 'computer',
  execute_code: 'computer',
  read_file: 'read_file',
  search_files: 'search_files',
  write_file: 'write_file',
  patch: 'edit_file',
  skill_view: 'read_playbook',
  skill_manage: 'edit_playbook',
  company_get: 'customer_read',
  company_list: 'customer_list',
  company_add: 'customer_add',
  company_update: 'customer_update',
  email_send: 'email_send',
  email_thread: 'email_read',
  email_inbox: 'email_inbox',
  email_mark_handled: 'email_handled',
  agenda_add: 'agenda_add',
  agenda_list: 'agenda_read',
  agenda_reschedule: 'agenda_move',
  agenda_cancel: 'agenda_cancel',
  decision_list: 'decision_read',
  decision_resolve: 'decision_close',
  delegate_task: 'start_job',
  answer_later: 'answer_later',
  worklog_get: 'worklog_read'
}

// Calls that never become a line: looking up which tools exist is plumbing; a
// report or a question reaches the boss as its own card; her to-do list and a
// reaction are not steps of work.
const HIDDEN = new Set([
  'tool_search',
  'tool_describe',
  'report_to_boss',
  'decision_ask',
  'todo',
  'todo_list',
  'todo_write',
  'react_to_message'
])

// The only stock cards the boss is shown as they are: a question put to them
// and a picture they asked for. Everything else is a step.
const KEPT_CARDS = new Set(['clarify', 'image_generate'])

export type StepKind = 'card' | 'hidden' | 'step'

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function parsed(value: unknown): unknown {
  if (typeof value !== 'string') {
    return value
  }

  try {
    return JSON.parse(value) as unknown
  } catch {
    return null
  }
}

function line(value: unknown): string {
  return typeof value === 'string' ? value.replace(/\s+/g, ' ').trim().slice(0, 300) : ''
}

/** `tool_call` runs one other tool by name: the step is that tool. */
export function unwrapCall(name: string, args: unknown): { args: Record<string, unknown>; name: string } {
  const own = record(args)

  if (name !== 'tool_call') {
    return { name, args: own }
  }

  const calls = parsed(own.calls)

  if (Array.isArray(calls) && calls.length === 1) {
    const inner = record(calls[0])

    if (typeof inner.name === 'string' && inner.name) {
      return { name: inner.name, args: record(parsed(inner.arguments)) }
    }
  }

  return { name, args: own }
}

export function stepKind(name: string, args: unknown): StepKind {
  const call = unwrapCall(name, args)

  if (KEPT_CARDS.has(call.name)) {
    return 'card'
  }

  return HIDDEN.has(call.name) ? 'hidden' : 'step'
}

/** The purpose line a call's own arguments carry (a call read back from history keeps it). */
export function statedPurpose(name: string, args: unknown): string {
  return line(record(args).purpose) || line(unwrapCall(name, args).args.purpose)
}

export function actionCode(name: string, args: unknown): keyof ProductText['action'] {
  return ACTIONS[unwrapCall(name, args).name] ?? 'other'
}

/**
 * The line shown for one step: her own purpose when there is one, otherwise
 * the plain wording for that kind of action, without its particulars.
 */
export function stepLine(step: Pick<Step, 'action' | 'purpose'>, text: ProductText): string {
  return step.purpose || fill(text.action[step.action] ?? text.action.other, {}) || text.action.other
}

// One step travels through the conversation store as a single string, so the
// store's own identity check tells a changed run from an unchanged one.
const FIELD = '\u0001'
const ROW = '\u0000'

export function encodeRow(kind: StepKind, step?: Step): string {
  return step ? [kind, step.id, step.state, step.action, step.purpose].join(FIELD) : kind
}

export function encodeRows(rows: readonly string[]): string {
  return rows.join(ROW)
}

/**
 * The rows of one stretch of tool calls, split into the cards kept in place
 * and the runs of steps between them. A hidden call leaves no trace and does
 * not break the run it sits in.
 */
export function splitSteps(encoded: string): StepItem[] {
  const items: StepItem[] = []
  let run: null | Step[] = null

  encoded.split(ROW).forEach((row, index) => {
    const [kind, id, state, action, ...rest] = row.split(FIELD)

    if (kind === 'card') {
      run = null
      items.push({ kind: 'card', index })

      return
    }

    if (kind !== 'step' || !id) {
      return
    }

    if (!run) {
      run = []
      items.push({ kind: 'run', steps: run })
    }

    run.push({
      id,
      state: state as StepState,
      action: action as keyof ProductText['action'],
      purpose: rest.join(FIELD)
    })
  })

  return items
}

/**
 * True when a passage is mostly Chinese: the only thinking the boss is offered
 * to read. Same rule the backend applies to a job's stored thinking.
 */
export function readsAsChinese(text: string): boolean {
  const letters = [...text.slice(0, 600)].filter(char => /\p{L}/u.test(char))

  if (letters.length < 4) {
    return false
  }

  return letters.filter(char => char >= '一' && char <= '鿿').length / letters.length >= 0.5
}
