// The line in the conversation that says where the boss left off, and the
// count behind the unread mark on the employee's row. See `../last-visit`.

import { useAuiState } from '@assistant-ui/react'
import { useStore } from '@nanostores/react'
import { useEffect, useRef } from 'react'

import { $unseenCount, $visitMark, markSeen } from '../last-visit'
import { useProductText } from '../messages'

import { systemEventId } from './events'

interface Dated {
  content?: unknown
  createdAt?: Date
  role?: string
}

const at = (message: Dated | undefined): number => message?.createdAt?.getTime() ?? 0

function textOf(message: Dated): string {
  const first = Array.isArray(message.content) ? (message.content[0] as { text?: unknown } | undefined) : undefined

  return typeof first?.text === 'string' ? first.text : ''
}

/** True for a message the boss typed: on their side, and not an event the system delivered. */
const fromBoss = (message: Dated) => message.role === 'user' && systemEventId(textOf(message)) === null

/**
 * Drawn above the row that holds the first message after the mark. Messages
 * run oldest to newest, so that is the one whose predecessor is not after it.
 */
export function SinceLastVisit({ indices }: { indices: readonly number[] }) {
  const text = useProductText()
  const mark = useStore($visitMark)
  const ref = useRef<HTMLDivElement | null>(null)

  const here = useAuiState(state => {
    if (mark === null) {
      return false
    }

    const messages = state.thread.messages as readonly Dated[]

    return indices.some(index => index > 0 && at(messages[index]) > mark && at(messages[index - 1]) <= mark)
  })

  // Once the line has been on screen for a moment, the boss has seen where they left off.
  useEffect(() => {
    const node = ref.current

    if (!here || !node) {
      return
    }

    let timer: number | undefined

    const observer = new IntersectionObserver(entries => {
      window.clearTimeout(timer)

      if (entries.some(entry => entry.isIntersecting)) {
        timer = window.setTimeout(markSeen, 2500)
      }
    })

    observer.observe(node)

    return () => {
      window.clearTimeout(timer)
      observer.disconnect()
    }
  }, [here])

  if (!here) {
    return null
  }

  return (
    <div
      className="flex items-center gap-3 py-1 text-[0.6875rem] text-(--ui-text-tertiary)"
      data-product-since-last-visit=""
      ref={ref}
      role="separator"
    >
      <span className="h-px flex-1 bg-(--ui-stroke-tertiary)" />
      <span className="shrink-0">{text.conversation.sinceLastVisit}</span>
      <span className="h-px flex-1 bg-(--ui-stroke-tertiary)" />
    </div>
  )
}

/**
 * Mounted once inside the conversation: counts what she has said since the
 * mark, and treats anything the boss says after it as having caught up.
 */
export function VisitWatcher() {
  const mark = useStore($visitMark)

  // One number in, one number out: negative when the boss has spoken since the mark.
  const count = useAuiState(state => {
    if (mark === null) {
      return 0
    }

    const messages = state.thread.messages as readonly Dated[]
    let said = 0

    for (let index = messages.length - 1; index >= 0 && at(messages[index]) > mark; index--) {
      if (fromBoss(messages[index]!)) {
        return -1
      }

      if (messages[index]!.role === 'assistant') {
        said += 1
      }
    }

    return said
  })

  useEffect(() => {
    // The boss has said something since: they have caught up, and the line has done its job.
    if (count < 0) {
      $visitMark.set(null)
    }

    $unseenCount.set(Math.max(0, count))
  }, [count, mark])

  return null
}
