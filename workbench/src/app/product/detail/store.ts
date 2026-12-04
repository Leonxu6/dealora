// What the detail panel is showing. One panel for the whole shell: anything
// opened (an email, a customer, a job) slides in from the right, and opening
// something from inside it stacks on top so "back" returns to where you were.

import { atom } from 'nanostores'

export type DetailItem =
  | { kind: 'customer'; id: number | string }
  | { kind: 'email'; id: number }
  | { kind: 'job'; id: string }
  | { kind: 'material'; id: string }
  | { kind: 'report'; id: number }
  | { kind: 'settings'; id: 'settings' }

export const $detailStack = atom<DetailItem[]>([])

const same = (a: DetailItem, b: DetailItem) => a.kind === b.kind && String(a.id) === String(b.id)

/** Open something from outside the panel: it replaces whatever was showing. */
export function openDetail(item: DetailItem) {
  $detailStack.set([item])
}

/** Open something from inside the panel: it goes on top of the current item. */
export function pushDetail(item: DetailItem) {
  const stack = $detailStack.get()
  const top = stack[stack.length - 1]

  if (top && same(top, item)) {
    return
  }

  $detailStack.set([...stack, item])
}

export function backDetail() {
  $detailStack.set($detailStack.get().slice(0, -1))
}

export function closeDetail() {
  $detailStack.set([])
}

export type RightTab = 'customers' | 'emails' | 'log' | 'tasks'

export const $rightTab = atom<RightTab>('tasks')
