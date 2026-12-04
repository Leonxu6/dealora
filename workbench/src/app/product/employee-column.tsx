import { useStore } from '@nanostores/react'

import { SidebarPanelLabel } from '@/app/shell/sidebar-label'
import { Badge } from '@/components/ui/badge'
import { RowButton } from '@/components/ui/row-button'
import { Settings } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { avatarColor, botAppearance, BotFace } from '@/plugins/hermes-bots/avatar'
import { $botMeta, botMetaKey, useRoster } from '@/plugins/hermes-bots/data'
import { displayName } from '@/plugins/hermes-bots/labels'

import { EMPLOYEE_PROFILE, useBoard } from './api'
import { closeDetail, openDetail } from './detail/store'
import { employeeStatus } from './labels'
import { $unseenCount } from './last-visit'
import { fill, useProductText } from './messages'

const capitalised = (name: string) => name.charAt(0).toUpperCase() + name.slice(1)

/**
 * The employees. One for now: the list is here so that a second employee is
 * one more row, and so the boss sees a person at work rather than a chat app.
 * The face is the roster's own (the same avatar the stock Bots rail draws).
 */
export function EmployeeColumn() {
  const text = useProductText()
  const { data: board, isError } = useBoard()
  const roster = useRoster()
  const allMeta = useStore($botMeta)
  const row = roster.data?.profiles?.find(profile => profile.name === EMPLOYEE_PROFILE)
  const meta = row ? allMeta[botMetaKey(row)] : undefined
  const { color, image, shape } = botAppearance(EMPLOYEE_PROFILE, meta)
  const status = employeeStatus(board, isError)
  const unseen = useStore($unseenCount)
  const name = row ? displayName(row, meta) : capitalised(EMPLOYEE_PROFILE)

  return (
    <aside className="flex w-52 shrink-0 flex-col border-r border-(--ui-stroke-tertiary) bg-(--ui-sidebar-surface-background)">
      <div className="flex h-10 shrink-0 items-center px-2">
        <SidebarPanelLabel>{text.employee.section}</SidebarPanelLabel>
      </div>
      <div className="px-1.5">
        <button
          aria-current="true"
          className="flex w-full min-w-0 items-center gap-2.5 rounded-md bg-(--ui-row-active-background) px-2 py-2 text-left"
          onClick={() => {
            closeDetail()
            // With something unread, the click goes to where the boss left off.
            document.querySelector('[data-product-since-last-visit]')?.scrollIntoView({ block: 'center' })
          }}
          type="button"
        >
          <div className={cn('shrink-0', status === 'offline' && 'opacity-60 grayscale')}>
            <BotFace
              color={avatarColor(color, EMPLOYEE_PROFILE)}
              image={image}
              mood={status === 'working' ? 'work' : 'idle'}
              name={EMPLOYEE_PROFILE}
              shape={shape}
              size={34}
            />
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[0.8125rem] font-medium text-(--ui-text-primary)">{name}</div>
            <div className="truncate text-xs text-(--ui-text-tertiary)">
              {text.employee.role} · {text.employee[status]}
            </div>
          </div>
          {unseen > 0 && (
            <Badge
              aria-label={fill(text.employee.unseen, { n: unseen })}
              className="tabular-nums"
              data-product-unseen=""
              title={fill(text.employee.unseen, { n: unseen })}
              variant="solid"
            >
              {unseen > 99 ? '99+' : unseen}
            </Badge>
          )}
        </button>
      </div>
      <div className="mt-auto px-1.5 pb-2">
        <RowButton
          className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[0.8125rem] text-(--ui-text-secondary) transition-colors hover:bg-(--chrome-action-hover) hover:text-(--ui-text-primary) hover:transition-none"
          data-product-settings-entry=""
          onClick={() => openDetail({ kind: 'settings', id: 'settings' })}
        >
          <Settings className="size-4 shrink-0" />
          {text.settings.open}
        </RowButton>
      </div>
    </aside>
  )
}
