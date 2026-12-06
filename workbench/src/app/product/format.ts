// Times and durations the way the product shows them. The employee keeps her
// records on her company's clock (the time zone set when she was hired), so every
// clock here is on that zone whatever the viewer's own: "09:30" means the same to
// the boss, to her and to the customer.

import { fill, type ProductText } from './messages'

const SAVED_ZONE = 'dealora.timezone'

function zoneOk(zone: unknown): zone is string {
  if (typeof zone !== 'string' || !zone) {
    return false
  }

  try {
    new Intl.DateTimeFormat('en', { timeZone: zone })

    return true
  } catch {
    return false
  }
}

function savedZone(): null | string {
  try {
    const zone = globalThis.localStorage?.getItem(SAVED_ZONE)

    return zoneOk(zone) ? zone : null
  } catch {
    return null
  }
}

let zone = savedZone() ?? Intl.DateTimeFormat().resolvedOptions().timeZone
let dayFormat = dayFormatter(zone)
let clockFormat = clockFormatter(zone)

function dayFormatter(timeZone: string) {
  return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' })
}

function clockFormatter(timeZone: string) {
  return new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', minute: '2-digit', hour12: false })
}

/** The employee's time zone (IANA), as her side reported it last. */
export function employeeTimeZone(): string {
  return zone
}

/** Put every clock in the product on the employee's time zone. Her side reports it with the
 *  board and the settings; it is kept for the next start, so times are right from the first frame. */
export function setEmployeeTimeZone(next: unknown): void {
  if (!zoneOk(next) || next === zone) {
    return
  }

  zone = next
  dayFormat = dayFormatter(next)
  clockFormat = clockFormatter(next)

  try {
    globalThis.localStorage?.setItem(SAVED_ZONE, next)
  } catch {
    // private mode: the zone is still right for this visit
  }
}

/** The zone the way the boss reads it in her language: 「香港時間」「Singapore Time」 */
export function zoneName(locale: string, timeZone: string = zone): string {
  for (const style of ['longGeneric', 'long'] as const) {
    try {
      const part = new Intl.DateTimeFormat(locale, { timeZone, timeZoneName: style })
        .formatToParts(new Date())
        .find(piece => piece.type === 'timeZoneName')

      if (part?.value) {
        return part.value
      }
    } catch {
      // an engine without this style: try the next one
    }
  }

  return timeZone
}

function parse(value?: null | string): Date | null {
  if (!value) {
    return null
  }

  const date = new Date(value)

  return Number.isNaN(date.getTime()) ? null : date
}

/** Whole calendar days on the employee's clock from `now` to `date` (negative = in the past). */
function dayOffset(date: Date, now: Date): number {
  const [a, b] = [dayFormat.format(date), dayFormat.format(now)].map(day => Date.parse(`${day}T00:00:00Z`))

  return Math.round((a - b) / 86_400_000)
}

/** The clock time alone, on the employee's clock: 「14:05」 */
export function clock(value?: null | string): string {
  const date = parse(value)

  return date ? clockFormat.format(date) : ''
}

/** The calendar day on the employee's clock, as the log names days: 「2026-12-04」 */
export function employeeDay(date: Date = new Date()): string {
  return dayFormat.format(date)
}

/** The day before a calendar day: 「2026-12-04」 → 「2026-12-03」 */
function dayBefore(day: string): string {
  const [year, month, date] = day.split('-').map(Number)

  return new Date(Date.UTC(year, month - 1, date - 1)).toISOString().slice(0, 10)
}

/** A day of the log in words: 「今日」「昨日」「12月3日」, "3 Dec" */
export function dayName(text: ProductText, day: string, now: Date = new Date()): string {
  const today = employeeDay(now)

  if (day === today) {
    return text.log.today
  }

  if (day === dayBefore(today)) {
    return text.log.yesterday
  }

  const [, month, date] = day.split('-').map(Number)

  return fill(text.log.day, { mon: text.time.months[month - 1], day: date })
}

/** 「今日 14:05」「昨日 23:55」「12月3日 14:05」, "3 Dec 14:05" */
export function when(text: ProductText, value?: null | string, now: Date = new Date()): string {
  const date = parse(value)

  if (!date) {
    return ''
  }

  const clock = clockFormat.format(date)
  const offset = dayOffset(date, now)

  if (offset === 0) {
    return fill(text.time.today, { clock })
  }

  if (offset === -1) {
    return fill(text.time.yesterday, { clock })
  }

  if (offset === 1) {
    return fill(text.time.tomorrow, { clock })
  }

  const [year, month, day] = dayFormat.format(date).split('-').map(Number)
  const sameYear = dayFormat.format(now).startsWith(`${year}-`)

  return fill(sameYear ? text.time.date : text.time.dateYear, { year, mon: text.time.months[month - 1], day, clock })
}

/** A length of time in its largest whole unit: 「45 秒」「12 分鐘」「3 小時」「2 天」 */
export function span(text: ProductText, milliseconds: number): string {
  const seconds = Math.max(0, Math.round(milliseconds / 1000))

  if (seconds < 60) {
    return fill(text.time.seconds, { n: seconds })
  }

  if (seconds < 3600) {
    return fill(text.time.minutes, { n: Math.floor(seconds / 60) })
  }

  if (seconds < 86_400) {
    return fill(text.time.hours, { n: Math.floor(seconds / 3600) })
  }

  return fill(text.time.days, { n: Math.floor(seconds / 86_400) })
}

/** How long ago `value` was, as a span. */
export function since(text: ProductText, value?: null | string, now: Date = new Date()): string {
  const date = parse(value)

  return date ? span(text, now.getTime() - date.getTime()) : ''
}

export function isPast(value?: null | string, now: Date = new Date()): boolean {
  const date = parse(value)

  return Boolean(date && date.getTime() <= now.getTime())
}

/** A web address as the boss reads it: the site, and the page when there is one. */
export function pageLabel(url: string): { host: string; path: string } {
  try {
    const parsed = new URL(url)
    const path = decodeURIComponent(parsed.pathname.replace(/\/$/, ''))

    return { host: parsed.hostname.replace(/^www\./, ''), path: path === '' ? '' : path }
  } catch {
    return { host: url, path: '' }
  }
}

const CODE = /(```[\s\S]*?```|`[^`\n]*`)/
// A web address written straight into the text (not already inside a link or
// angle brackets) that runs directly into non-Latin text.
const RUN_ON_LINK = /(?<![\w(<[\]"'=])https?:\/\/[^\s<>|`\u0080-￿]+(?=[\u0080-￿])/g
const TRAILING = /[.,;:!?'"*_~)]$/

/**
 * Notes written in Chinese often put an address right against the next word
 * or a full-width mark (「官網 https://a.com｜電話」). The markdown renderer
 * then takes the whole run as one address, finds it invalid and marks it as
 * blocked. Ending the address where its Latin text ends keeps it a working
 * link. Code is left as written.
 */
export function boundedLinks(markdown: string): string {
  return markdown
    .split(CODE)
    .map((part, index) =>
      index % 2 === 1
        ? part
        : part.replace(RUN_ON_LINK, found => {
            let address = found

            while (TRAILING.test(address)) {
              // A closing bracket that pairs with one inside the address belongs to it.
              if (address.endsWith(')') && address.split('(').length > address.split(')').length - 1) {
                break
              }

              address = address.slice(0, -1)
            }

            return `<${address}>${found.slice(address.length)}`
          })
    )
    .join('')
}
