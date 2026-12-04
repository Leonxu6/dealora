// When the boss was last looking at the workbench. Coming back after a while
// away, the conversation marks where they left off ("since you last looked")
// and the employee's row carries a count of what she has said since.
//
// "Looking" is the page visible and focused. The moment is written down while
// that holds; returning after more than AWAY_MS turns the last written moment
// into the mark. Seeing the line clears the count and leaves the line where
// it is until the next return; saying something to her removes the line too.

import { atom } from 'nanostores'

const KEY = 'dealora.product.lastSeenAt'
/** A gap shorter than this is a glance elsewhere, not being away. */
export const AWAY_MS = 10 * 60_000
const BEAT_MS = 30_000

/** Messages after this moment (ms) are new since the boss last looked; null when there is nothing to mark. */
export const $visitMark = atom<null | number>(null)
/** How many of her messages after the mark the boss has not been shown yet. */
export const $unseenCount = atom(0)

function stored(): null | number {
  try {
    const value = Number(window.localStorage.getItem(KEY))

    return Number.isFinite(value) && value > 0 ? value : null
  } catch {
    return null
  }
}

function write(now: number) {
  try {
    window.localStorage.setItem(KEY, String(now))
  } catch {
    // Storage unavailable: the mark simply does not survive a reload.
  }
}

const looking = () => document.visibilityState === 'visible' && document.hasFocus()

/** The mark a return at `now` leaves, given the last moment written down. */
export function markOnReturn(last: null | number, now: number): null | number {
  return last !== null && now - last > AWAY_MS ? last : null
}

/** The boss has caught up: nothing is unseen any more. The line stays where it is. */
export function markSeen() {
  $unseenCount.set(0)
}

/** Start keeping track; returns the function that stops it. */
export function trackVisits(): () => void {
  let present = false

  const check = () => {
    const now = Date.now()

    if (!looking()) {
      present = false

      return
    }

    if (!present) {
      present = true

      const mark = markOnReturn(stored(), now)

      if (mark !== null) {
        $visitMark.set(mark)
      }
    }

    write(now)
  }

  check()

  const beat = window.setInterval(check, BEAT_MS)
  const events = ['visibilitychange', 'focus', 'blur', 'pagehide'] as const

  for (const name of events) {
    ;(name === 'visibilitychange' ? document : window).addEventListener(name, check)
  }

  return () => {
    window.clearInterval(beat)

    for (const name of events) {
      ;(name === 'visibilitychange' ? document : window).removeEventListener(name, check)
    }
  }
}
