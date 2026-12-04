// Drawn where the stock transcript draws its tool rows. See `./steps` for what
// counts as a step and how it is worded.

import { useAuiState } from '@assistant-ui/react'
import { useStore } from '@nanostores/react'
import { useQuery } from '@tanstack/react-query'
import { Children, type FC, Fragment, type PropsWithChildren, useMemo } from 'react'

import { selectMessageRunning, toolCallFailed } from '@/components/assistant-ui/tool/fallback-model'
import {
  SCAFFOLD_GLYPH_CLASS,
  SCAFFOLD_LABEL_CLASS,
  SCAFFOLD_META_CLASS,
  ScaffoldRow
} from '@/components/chat/scaffold-row'
import { FadeText } from '@/components/ui/fade-text'
import { GlyphSpinner } from '@/components/ui/glyph-spinner'
import { AlertCircle, Check } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { $toolDisclosureOpen, setToolDisclosureOpen } from '@/store/tool-view'

import { call, EMPLOYEE_PROFILE } from '../api'
import { fill, type ProductText, useProductText } from '../messages'

import {
  actionCode,
  encodeRow,
  encodeRows,
  splitSteps,
  statedPurpose,
  type Step,
  stepKind,
  stepLine,
  type StepState
} from './steps'

// A call that arrives over the live stream has had its purpose taken off
// before it ran; the backend remembers it by call id. Kept for the life of the
// page, so a settled turn still reads the same without asking again.
const heard = new Map<string, string>()

function useHeardPurposes(steps: readonly Step[], live: boolean): void {
  const missing = steps.filter(step => !step.purpose && !heard.has(step.id)).map(step => step.id)
  const key = missing.join(',')

  useQuery({
    enabled: missing.length > 0,
    queryKey: ['dealora-product', EMPLOYEE_PROFILE, 'purposes', key],
    queryFn: async () => {
      const { purposes } = await call<{ purposes: Record<string, string> }>('purposes', { ids: missing })

      for (const [id, said] of Object.entries(purposes)) {
        heard.set(id, said)
      }

      return purposes
    },
    // The purpose is recorded the moment the call starts; ask again only while it may still be on its way.
    refetchInterval: live ? 1500 : false,
    retry: false,
    staleTime: Infinity
  })
}

function wording(step: Step, text: ProductText): string {
  return stepLine({ action: step.action, purpose: step.purpose || heard.get(step.id) || '' }, text)
}

function StepGlyph({ state }: { state: StepState }) {
  return (
    <span className={cn(SCAFFOLD_GLYPH_CLASS, 'mt-[0.2em] self-start')}>
      {state === 'running' ? (
        <GlyphSpinner className="text-[0.7rem]" />
      ) : state === 'failed' ? (
        <AlertCircle className="size-3 opacity-80" />
      ) : (
        <Check className="size-3 opacity-60" />
      )}
    </span>
  )
}

function StepLine({ step, text }: { step: Step; text: ProductText }) {
  return (
    <div className="flex min-w-0 items-start gap-1.5 text-(--ui-text-tertiary)" data-product-step={step.state}>
      <StepGlyph state={step.state} />
      <span className={cn(SCAFFOLD_LABEL_CLASS, 'min-w-0 wrap-anywhere', step.state === 'running' && 'shimmer')}>
        {wording(step, text)}
      </span>
      {step.state === 'failed' && (
        <span className={cn(SCAFFOLD_META_CLASS, 'mt-[0.35em]')}>{text.steps.failed}</span>
      )}
    </div>
  )
}

/** One run of steps: a single line, or a line that opens into the list of what each step was for. */
export const StepRun: FC<{ live: boolean; runKey: string; steps: Step[] }> = ({ live, runKey, steps }) => {
  const text = useProductText()
  const disclosureId = `product-steps:${runKey}`
  const open = useStore($toolDisclosureOpen(disclosureId)) ?? false

  useHeardPurposes(steps, live)

  if (steps.length === 1) {
    return (
      <div className="min-w-0 max-w-full" data-conversation-scaffold="" data-slot="tool-block">
        <StepLine step={steps[0]!} text={text} />
      </div>
    )
  }

  const current = steps[steps.length - 1]!
  const failed = steps.filter(step => step.state === 'failed').length

  return (
    <div
      className="grid min-w-0 max-w-full gap-(--tool-row-gap)"
      data-conversation-scaffold=""
      data-product-steps={live ? 'live' : 'settled'}
      data-slot="tool-block"
    >
      <ScaffoldRow onToggle={() => setToolDisclosureOpen(disclosureId, !open)} open={open}>
        {live ? (
          <>
            <span className={SCAFFOLD_GLYPH_CLASS}>
              <GlyphSpinner className="text-[0.7rem]" />
            </span>
            <FadeText className={cn(SCAFFOLD_LABEL_CLASS, 'truncate')}>
              <span className="shimmer">{wording(current, text)}</span>
            </FadeText>
            <span className={SCAFFOLD_META_CLASS}>{fill(text.steps.nth, { n: steps.length })}</span>
          </>
        ) : (
          <>
            <span className={cn(SCAFFOLD_LABEL_CLASS, 'shrink-0')}>{fill(text.steps.count, { n: steps.length })}</span>
            <FadeText className={cn(SCAFFOLD_LABEL_CLASS, 'truncate')}>
              {steps.map(step => wording(step, text)).join(text.steps.joiner)}
            </FadeText>
            {failed > 0 && <span className={SCAFFOLD_META_CLASS}>{fill(text.steps.failedCount, { n: failed })}</span>}
          </>
        )}
      </ScaffoldRow>
      {open && (
        <div className="grid min-w-0 max-w-full gap-0.5 pb-0.5">
          {steps.map(step => (
            <StepLine key={step.id} step={step} text={text} />
          ))}
        </div>
      )}
    </div>
  )
}

interface CallFacts {
  action: keyof ProductText['action']
  kind: ReturnType<typeof stepKind>
  name: string
  purpose: string
}

// Reading a call's arguments means parsing them. The conversation store asks
// on every streamed token, so the answer is kept against the arguments object.
const factsOf = new WeakMap<object, CallFacts>()

function callFacts(name: string, args: unknown): CallFacts {
  const cached = args && typeof args === 'object' ? factsOf.get(args) : undefined

  if (cached?.name === name) {
    return cached
  }

  const facts = { name, kind: stepKind(name, args), action: actionCode(name, args), purpose: statedPurpose(name, args) }

  if (args && typeof args === 'object') {
    factsOf.set(args, facts)
  }

  return facts
}

/**
 * A stretch of consecutive tool calls as the boss sees it. The stock rows
 * (`children`) are kept only for the few cards that are themselves the point
 * of the turn; every other call is a purpose line.
 */
export const ProductToolGroup: FC<PropsWithChildren<{ endIndex: number; startIndex: number }>> = ({
  children,
  endIndex,
  startIndex
}) => {
  // One string, so the store's identity check tells a changed stretch from an unchanged one.
  const encoded = useAuiState(state => {
    const running = selectMessageRunning(state)

    return encodeRows(
      state.message.parts.slice(Math.max(0, startIndex), endIndex + 1).map(part => {
        if (part.type !== 'tool-call') {
          return encodeRow('hidden')
        }

        const facts = callFacts(part.toolName, part.args)

        if (facts.kind !== 'step') {
          return encodeRow(facts.kind)
        }

        return encodeRow('step', {
          id: part.toolCallId,
          action: facts.action,
          purpose: facts.purpose,
          state: toolCallFailed(part) ? 'failed' : part.result === undefined && running ? 'running' : 'ok'
        })
      })
    )
  })

  // Live means the turn is still working and nothing has come after this stretch.
  const live = useAuiState(state => selectMessageRunning(state) && endIndex >= state.message.parts.length - 1)
  const messageId = useAuiState(state => state.message.id)
  const items = useMemo(() => splitSteps(encoded), [encoded])
  const rows = Children.toArray(children)

  return (
    <>
      {items.map((item, position) =>
        item.kind === 'card' ? (
          <Fragment key={`card:${item.index}`}>{rows[item.index]}</Fragment>
        ) : (
          <StepRun
            key={`run:${item.steps[0]!.id}`}
            live={live && position === items.length - 1}
            runKey={`${messageId}:${item.steps[0]!.id}`}
            steps={item.steps}
          />
        )
      )}
    </>
  )
}
