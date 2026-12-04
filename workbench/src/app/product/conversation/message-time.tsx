// The time under a message, on the product's clock: every time the boss sees
// is Hong Kong time, whatever time zone this computer is set to.

import { cn } from '@/lib/utils'

import { clock, hongKongDay, when } from '../format'
import { useProductText } from '../messages'

export function ProductMessageTime({ className, seconds }: { className?: string; seconds: number }) {
  const text = useProductText()
  const date = new Date(seconds * 1000)
  const iso = date.toISOString()
  const now = new Date()

  return (
    <time
      className={cn(
        'pointer-events-auto cursor-default select-none whitespace-nowrap text-[0.6875rem] leading-5 tabular-nums text-(--ui-text-tertiary)',
        className
      )}
      dateTime={iso}
      title={when(text, iso, now)}
    >
      {hongKongDay(date) === hongKongDay(now) ? clock(iso) : when(text, iso, now)}
    </time>
  )
}
