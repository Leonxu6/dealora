/**
 * The right-hand workbench: what the employee is doing, its task list, prospects,
 * mailbox and what it currently knows. Read-only views over the agent plugin's
 * data, except "reply as the buyer" (phase 1's simulated inbox).
 */

import { Button, cn, Codicon, Tabs, TabsList, TabsTrigger, Textarea, Tip, useQueryClient } from '@hermes/plugin-sdk'
import { type ReactNode, useMemo, useState } from 'react'

import {
  ago,
  call,
  type Card,
  cardStatusLabel,
  type Company,
  type Email,
  EMPLOYEE_PROFILE,
  epoch,
  localTime,
  openCardSession,
  type Stage,
  STAGE_LABEL,
  STAGES,
  useCompanies,
  useCompany,
  useEmails,
  useEmployeeContext,
  useOverview,
  useTasks
} from './api'

type Tab = 'tasks' | 'prospects' | 'email' | 'context'

const muted = 'text-(--ui-text-tertiary)'
const faint = 'text-(--ui-text-quaternary)'

function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section className="mt-3">
      <h3 className={cn('mb-1 flex items-center gap-1.5 px-1 text-[0.6875rem] font-medium uppercase tracking-wide', muted)}>
        {title}
        {count !== undefined ? <span className={cn('tabular-nums', faint)}>{count}</span> : null}
      </h3>
      <div className="flex flex-col gap-0.5">{children}</div>
    </section>
  )
}

function Row({ children, onClick, title }: { children: ReactNode; onClick?: () => void; title?: string }) {
  const row = (
    <button
      className={cn(
        'flex w-full min-w-0 items-start gap-2 rounded-md px-1.5 py-1.5 text-left text-[0.8125rem]',
        onClick ? 'hover:bg-(--chrome-action-hover)' : 'cursor-default'
      )}
      onClick={onClick}
      type="button"
    >
      {children}
    </button>
  )

  return title ? <Tip label={title}>{row}</Tip> : row
}

function Empty({ children }: { children: ReactNode }) {
  return <div className={cn('px-1.5 py-2 text-[0.75rem]', faint)}>{children}</div>
}

// ---------------------------------------------------------------- header

function Header() {
  const { data: overview } = useOverview()
  const { data: tasks } = useTasks()
  const running = tasks?.filter(t => t.status === 'running') ?? []
  const queued = tasks?.filter(t => t.status === 'ready' || t.status === 'todo').length ?? 0
  const today = overview?.today

  return (
    <div className="border-b border-(--ui-border-subtle,rgba(127,127,127,.15)) px-3 py-2.5">
      <div className="flex items-center gap-2">
        <span
          className={cn('size-2 rounded-full', running.length ? 'bg-emerald-500' : 'bg-(--ui-text-quaternary)')}
        />
        <span className="text-[0.875rem] font-semibold">Dora</span>
        <span className={cn('text-[0.75rem]', muted)}>AI 销售员工</span>
      </div>
      <div className={cn('mt-1 truncate text-[0.75rem]', muted)}>
        {running.length
          ? `正在做 ${running.length} 件事：${running.map(t => t.title).join('、')}`
          : queued
            ? `${queued} 件事排队中`
            : '空闲，等下一次心跳'}
      </div>
      {today ? (
        <div className={cn('mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[0.6875rem] tabular-nums', muted)}>
          <span>今天找到 {today.companies_found} 家</span>
          <span>调研 {today.researched}</span>
          <span>发信 {today.emails_first + today.emails_follow_up}</span>
          <span>回复 {today.replies}</span>
          <span>演示 {today.demos}</span>
          {overview?.spend_today ? <span>花费 ${overview.spend_today.usd.toFixed(3)}</span> : null}
        </div>
      ) : null}
    </div>
  )
}

// ---------------------------------------------------------------- tasks

const DOT: Record<string, string> = {
  running: 'bg-emerald-500',
  ready: 'bg-sky-400',
  todo: 'bg-sky-300',
  scheduled: 'bg-violet-400',
  blocked: 'bg-amber-500',
  triage: 'bg-amber-400',
  review: 'bg-amber-400',
  done: 'bg-(--ui-text-quaternary)'
}

function CardRow({ card }: { card: Card }) {
  const when =
    card.status === 'running'
      ? `${ago(card.started_at)}`
      : card.status === 'scheduled'
        ? `${localTime(card.start_at)} 开始`
        : card.status === 'done'
          ? ago(card.completed_at) + '前'
          : ''

  return (
    <Row onClick={() => openCardSession(card)} title={card.body ?? undefined}>
      <span className={cn('mt-1.5 size-1.5 shrink-0 rounded-full', DOT[card.status] ?? 'bg-(--ui-text-quaternary)')} />
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 leading-snug">{card.title}</span>
        <span className={cn('mt-0.5 flex gap-2 text-[0.6875rem]', faint)}>
          <span>{cardStatusLabel[card.status] ?? card.status}</span>
          {card.company ? <span className="truncate">{card.company.name}</span> : null}
          {when ? <span className="tabular-nums">{when}</span> : null}
          {card.consecutive_failures ? <span className="text-amber-500">失败 {card.consecutive_failures} 次</span> : null}
        </span>
      </span>
    </Row>
  )
}

function TasksTab() {
  const { data: tasks, error } = useTasks()

  if (error) {
    return <Empty>读不到任务列表：{String(error)}</Empty>
  }

  if (!tasks) {
    return <Empty>加载中…</Empty>
  }

  const by = (statuses: string[]) => tasks.filter(t => statuses.includes(t.status))
  const scheduled = by(['scheduled']).sort((a, b) => (a.start_at ?? '').localeCompare(b.start_at ?? ''))
  const done = by(['done']).sort((a, b) => epoch(b.completed_at) - epoch(a.completed_at)).slice(0, 20)
  const stuck = by(['blocked', 'triage', 'review'])

  return (
    <>
      <Section count={by(['running']).length} title="进行中">
        {by(['running']).map(c => <CardRow card={c} key={c.id} />)}
        {by(['running']).length ? null : <Empty>现在没有在做的事</Empty>}
      </Section>
      <Section count={by(['ready', 'todo']).length} title="排队">
        {by(['ready', 'todo']).map(c => <CardRow card={c} key={c.id} />)}
      </Section>
      <Section count={scheduled.length} title="定时">
        {scheduled.map(c => <CardRow card={c} key={c.id} />)}
      </Section>
      {stuck.length ? (
        <Section count={stuck.length} title="卡住">
          {stuck.map(c => <CardRow card={c} key={c.id} />)}
        </Section>
      ) : null}
      <Section count={done.length} title="最近完成">
        {done.map(c => <CardRow card={c} key={c.id} />)}
      </Section>
    </>
  )
}

// ---------------------------------------------------------------- prospects

const STAGE_TONE: Record<Stage, string> = {
  new: 'bg-sky-400',
  researched: 'bg-sky-500',
  needs_contact: 'bg-amber-400',
  emailed: 'bg-violet-400',
  replied: 'bg-emerald-400',
  demo_booked: 'bg-emerald-600',
  parked: 'bg-(--ui-text-quaternary)',
  closed: 'bg-(--ui-text-quaternary)'
}

function CompanyDetail({ slug, onBack }: { slug: string; onBack: () => void }) {
  const { data } = useCompany(slug)

  if (!data) {
    return <Empty>加载中…</Empty>
  }

  const c = data.company

  const field = (label: string, value?: string | null) =>
    value ? (
      <div className="flex gap-2 text-[0.75rem]">
        <span className={cn('w-16 shrink-0', faint)}>{label}</span>
        <span className="min-w-0 whitespace-pre-wrap break-words">{value}</span>
      </div>
    ) : null

  return (
    <div className="pt-2">
      <button className={cn('mb-2 flex items-center gap-1 text-[0.75rem]', muted)} onClick={onBack} type="button">
        <Codicon name="arrow-left" size="0.75rem" /> 全部客户
      </button>
      <div className="px-1">
        <div className="text-[0.9375rem] font-semibold">{c.name}</div>
        <div className={cn('mt-0.5 text-[0.75rem]', muted)}>
          {STAGE_LABEL[c.stage]}
          {c.industry ? ` · ${c.industry}` : ''}
          {c.location ? ` · ${c.location}` : ''}
        </div>
        <div className="mt-2 flex flex-col gap-1">
          {field('官网', c.website)}
          {field('需求', c.need)}
          {field('依据', c.evidence)}
          {field('联系人', [c.contact_name, c.contact_role, c.contact_email].filter(Boolean).join(' · ') || null)}
          {field('下一步', c.next_action ? `${c.next_action}${c.next_action_at ? `（${localTime(c.next_action_at)}）` : ''}` : null)}
          {field('结案原因', c.close_reason)}
          {c.do_not_contact ? field('注意', '对方要求不再联系') : null}
        </div>
      </div>
      {data.notes ? (
        <Section title="调研笔记">
          <div className="whitespace-pre-wrap px-1 text-[0.75rem] leading-relaxed">{data.notes}</div>
        </Section>
      ) : null}
      <Section count={data.emails.length} title="邮件">
        {data.emails.map(e => <EmailItem email={e} key={e.id} />)}
        {data.emails.length ? null : <Empty>还没有往来</Empty>}
      </Section>
      <Section title="经过">
        {data.history.slice(0, 30).map(ev => (
          <div className="flex gap-2 px-1 text-[0.6875rem]" key={ev.id}>
            <span className={cn('w-24 shrink-0 tabular-nums', faint)}>{localTime(ev.ts)}</span>
            <span className={cn('min-w-0 break-words', muted)}>{describeEvent(ev.kind, ev.detail)}</span>
          </div>
        ))}
      </Section>
    </div>
  )
}

function describeEvent(kind: string, detail?: Record<string, unknown> | null): string {
  const d = detail ?? {}

  switch (kind) {
    case 'added':
      return '加入客户库'

    case 'stage':
      return `阶段：${STAGE_LABEL[d.from as Stage] ?? d.from} → ${STAGE_LABEL[d.to as Stage] ?? d.to}`

    case 'email_out':
      return `发信：${d.subject ?? ''}`

    case 'email_in':
      return `收到回信：${d.subject ?? ''}`

    case 'next_step':
      return '定下一步'

    default:
      return kind
  }
}

function ProspectsTab() {
  const { data } = useCompanies()
  const [stage, setStage] = useState<Stage | null>(null)
  const [selected, setSelected] = useState<string | null>(null)

  if (selected) {
    return <CompanyDetail onBack={() => setSelected(null)} slug={selected} />
  }

  if (!data) {
    return <Empty>加载中…</Empty>
  }

  const list = stage ? data.companies.filter(c => c.stage === stage) : data.companies

  return (
    <>
      <div className="mt-2 flex flex-wrap gap-1 px-1">
        {STAGES.map(s => (
          <button
            className={cn(
              'flex items-center gap-1 rounded px-1.5 py-0.5 text-[0.6875rem] ring-1 ring-(--ui-border-subtle,rgba(127,127,127,.25))',
              stage === s ? 'bg-(--chrome-action-hover) text-foreground' : muted
            )}
            key={s}
            onClick={() => setStage(stage === s ? null : s)}
            type="button"
          >
            <span className={cn('size-1.5 rounded-full', STAGE_TONE[s])} />
            {STAGE_LABEL[s]}
            <span className="tabular-nums">{data.counts[s] ?? 0}</span>
          </button>
        ))}
      </div>
      <Section count={list.length} title={stage ? STAGE_LABEL[stage] : '全部客户'}>
        {list.map((c: Company) => (
          <Row key={c.id} onClick={() => setSelected(c.slug)}>
            <span className={cn('mt-1.5 size-1.5 shrink-0 rounded-full', STAGE_TONE[c.stage])} />
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline gap-2">
                <span className="truncate font-medium">{c.name}</span>
                <span className={cn('shrink-0 text-[0.6875rem]', faint)}>{STAGE_LABEL[c.stage]}</span>
              </span>
              {c.need ? <span className={cn('line-clamp-2 text-[0.75rem]', muted)}>{c.need}</span> : null}
              {c.next_action ? (
                <span className={cn('block truncate text-[0.6875rem]', faint)}>
                  下一步：{c.next_action}
                  {c.next_action_at ? `（${localTime(c.next_action_at)}）` : ''}
                </span>
              ) : null}
            </span>
          </Row>
        ))}
        {list.length ? null : <Empty>还没有公司</Empty>}
      </Section>
    </>
  )
}

// ---------------------------------------------------------------- email

function EmailItem({ email }: { email: Email }) {
  const [open, setOpen] = useState(false)

  return (
    <Row onClick={() => setOpen(v => !v)}>
      <Codicon
        className={cn('mt-0.5 shrink-0', email.direction === 'in' ? 'text-emerald-500' : muted)}
        name={email.direction === 'in' ? 'arrow-down' : 'arrow-up'}
        size="0.75rem"
      />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline gap-2">
          <span className="truncate font-medium">{email.subject}</span>
          <span className={cn('ml-auto shrink-0 text-[0.6875rem] tabular-nums', faint)}>{localTime(email.created_at)}</span>
        </span>
        <span className={cn('block text-[0.6875rem]', faint)}>
          {email.direction === 'in' ? `来自 ${email.from_addr}` : `发给 ${email.to_addr}`}
          {email.kind === 'follow_up' ? ' · 跟进' : ''}
          {email.intent ? ` · ${email.intent}` : ''}
          {email.direction === 'in' && email.status === 'unread' ? ' · 未处理' : ''}
        </span>
        <span className={cn('mt-0.5 block whitespace-pre-wrap text-[0.75rem]', open ? '' : 'line-clamp-2', muted)}>
          {email.body}
        </span>
      </span>
    </Row>
  )
}

function BuyerReply({ company }: { company: string }) {
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const queryClient = useQueryClient()

  const send = async () => {
    setBusy(true)
    setNote(null)

    try {
      await call('buyer_reply', { company, body })
      setBody('')
      setNote('已作为买家回信，Dora 会马上处理。')
      void queryClient.invalidateQueries({ queryKey: ['dealora', EMPLOYEE_PROFILE] })
    } catch (err) {
      setNote(`没发出去：${String(err)}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-2 flex flex-col gap-1.5 px-1">
      <Textarea onChange={e => setBody(e.target.value)} placeholder="以这家公司的身份回信（模拟买家）" rows={3} value={body} />
      <div className="flex items-center gap-2">
        <Button disabled={busy || !body.trim()} onClick={send} size="sm">
          以买家身份回复
        </Button>
        {note ? <span className={cn('text-[0.6875rem]', muted)}>{note}</span> : null}
      </div>
    </div>
  )
}

function EmailTab() {
  const { data: emails } = useEmails()
  const [thread, setThread] = useState<string | null>(null)

  const threads = useMemo(() => {
    const map = new Map<string, { name: string; emails: Email[] }>()

    for (const e of emails ?? []) {
      const slug = e.company_slug ?? String(e.company_id)
      const entry = map.get(slug) ?? { name: e.company_name ?? slug, emails: [] }
      entry.emails.push(e)
      map.set(slug, entry)
    }

    return [...map.entries()]
  }, [emails])

  if (!emails) {
    return <Empty>加载中…</Empty>
  }

  if (thread) {
    const entry = threads.find(([slug]) => slug === thread)?.[1]

    return (
      <div className="pt-2">
        <button className={cn('mb-1 flex items-center gap-1 text-[0.75rem]', muted)} onClick={() => setThread(null)} type="button">
          <Codicon name="arrow-left" size="0.75rem" /> 全部邮件
        </button>
        <div className="px-1 text-[0.9375rem] font-semibold">{entry?.name}</div>
        <Section count={entry?.emails.length} title="往来">
          {[...(entry?.emails ?? [])].reverse().map(e => <EmailItem email={e} key={e.id} />)}
        </Section>
        <BuyerReply company={thread} />
      </div>
    )
  }

  return (
    <Section count={threads.length} title="按公司">
      {threads.map(([slug, t]) => {
        const last = t.emails[0]
        const unread = t.emails.some(e => e.direction === 'in' && e.status === 'unread')

        return (
          <Row key={slug} onClick={() => setThread(slug)}>
            <span className={cn('mt-1.5 size-1.5 shrink-0 rounded-full', unread ? 'bg-emerald-500' : 'bg-transparent')} />
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline gap-2">
                <span className="truncate font-medium">{t.name}</span>
                <span className={cn('ml-auto shrink-0 text-[0.6875rem] tabular-nums', faint)}>{localTime(last.created_at)}</span>
              </span>
              <span className={cn('block truncate text-[0.75rem]', muted)}>
                {last.direction === 'in' ? '↓ ' : '↑ '}
                {last.subject}
              </span>
              <span className={cn('text-[0.6875rem]', faint)}>{t.emails.length} 封</span>
            </span>
          </Row>
        )
      })}
      {threads.length ? null : <Empty>还没有发过信</Empty>}
    </Section>
  )
}

// ---------------------------------------------------------------- context

function Collapsible({ title, children, defaultOpen = false }: { title: string; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)

  return (
    <section className="mt-2">
      <button className={cn('flex w-full items-center gap-1 px-1 text-[0.75rem] font-medium', muted)} onClick={() => setOpen(v => !v)} type="button">
        <Codicon className={cn('transition-transform', open && 'rotate-90')} name="chevron-right" size="0.7rem" />
        {title}
      </button>
      {open ? <div className="mt-1 px-1">{children}</div> : null}
    </section>
  )
}

function ContextTab() {
  const { data } = useEmployeeContext()

  if (!data) {
    return <Empty>加载中…</Empty>
  }

  const text = (value: string | null, empty: string) =>
    value ? <div className="whitespace-pre-wrap text-[0.75rem] leading-relaxed">{value}</div> : <Empty>{empty}</Empty>

  return (
    <div className="pt-1">
      <Collapsible defaultOpen title="岗位说明（SOUL.md）">
        {text(data.soul, '没有岗位说明')}
      </Collapsible>
      <Collapsible title={`技能（${data.skills.length}）`}>
        {data.skills.map(s => (
          <div className="py-1 text-[0.75rem]" key={`${s.source}:${s.name}`}>
            <span className="font-medium">{s.name}</span>
            <span className={cn('ml-2 text-[0.6875rem]', faint)}>{s.source === 'employee' ? '我们写的' : '员工自己长出来的'}</span>
            <div className={muted}>{s.description}</div>
          </div>
        ))}
      </Collapsible>
      <Collapsible title="记忆（MEMORY.md）">{text(data.memory, '还没有记忆')}</Collapsible>
      <Collapsible title="老板偏好（USER.md）">{text(data.user, '还没有记录')}</Collapsible>
      <Collapsible title={`资料（${data.knowledge.length}）`}>
        {data.knowledge.map(k => (
          <div className={cn('text-[0.75rem]', muted)} key={k.name}>
            {k.name} <span className={faint}>{Math.ceil(k.size / 1024)} KB</span>
          </div>
        ))}
      </Collapsible>
    </div>
  )
}

// ---------------------------------------------------------------- pane

export function Workbench() {
  const [tab, setTab] = useState<Tab>('tasks')

  return (
    <div className="flex h-full min-h-0 flex-col">
      <Header />
      <Tabs className="px-2 pt-2" onValueChange={v => setTab(v as Tab)} value={tab}>
        <TabsList>
          <TabsTrigger value="tasks">任务</TabsTrigger>
          <TabsTrigger value="prospects">客户</TabsTrigger>
          <TabsTrigger value="email">邮件</TabsTrigger>
          <TabsTrigger value="context">上下文</TabsTrigger>
        </TabsList>
      </Tabs>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {tab === 'tasks' ? <TasksTab /> : tab === 'prospects' ? <ProspectsTab /> : tab === 'email' ? <EmailTab /> : <ContextTab />}
      </div>
    </div>
  )
}
