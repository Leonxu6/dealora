// The boss's settings, first version: language, when the daily report is
// written, the materials she works from (view only), and what this is. The
// employee's side keeps the settings; this page reads and changes them there.

import { useState } from 'react'

import { SegmentedControl } from '@/components/ui/segmented-control'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useI18n } from '@/i18n'
import { isProductLocale, PRODUCT_LOCALES, type ProductLocale, saveProductLocale } from '@/i18n/product-locale'
import { ChevronRight, FileText } from '@/lib/icons'

import { useMaterials, useSaveSettings, useSettings } from '../api'
import { when, zoneName } from '../format'
import { fill, useProductText } from '../messages'
import { META_CLASS, PanelRow, Quiet, useNow } from '../parts'

import { DetailHeader, DetailSection } from './parts'
import { pushDetail } from './store'

// Every half hour from the afternoon into the evening, when an end-of-day report makes sense.
const REVIEW_TIMES = Array.from({ length: 17 }, (_, index) => {
  const minutes = 15 * 60 + index * 30

  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
})

function Hint({ children }: { children: string }) {
  return <p className="mt-2 text-xs leading-relaxed text-(--ui-text-tertiary)">{children}</p>
}

function useSaving() {
  const [state, setState] = useState<'failed' | 'idle' | 'saving'>('idle')

  const run = async (work: () => Promise<unknown>) => {
    setState('saving')

    try {
      await work()
      setState('idle')
    } catch {
      setState('failed')
    }
  }

  return [state, run] as const
}

function SavingNote({ state }: { state: 'failed' | 'idle' | 'saving' }) {
  const text = useProductText()

  if (state === 'idle') {
    return null
  }

  return (
    <p className={state === 'failed' ? 'mt-2 text-xs text-(--ui-text-danger,#dc2626)' : `mt-2 ${META_CLASS}`} role="status">
      {state === 'failed' ? text.settings.failed : text.settings.saving}
    </p>
  )
}

function LanguageSection() {
  const text = useProductText()
  const { locale, setLocale } = useI18n()
  const save = useSaveSettings()
  const [state, run] = useSaving()
  const current: ProductLocale = isProductLocale(locale) ? locale : 'zh-hant'

  // The employee's side changes first: the boss's language is hers to speak too.
  const choose = (next: ProductLocale) =>
    run(async () => {
      if (next === current) {
        return
      }

      await save({ language: next })
      saveProductLocale(next)
      await setLocale(next)
    })

  return (
    <DetailSection title={text.settings.language}>
      <SegmentedControl
        disabled={state === 'saving'}
        onChange={id => void choose(id)}
        options={PRODUCT_LOCALES.map(id => ({ id, label: text.languageName[id] }))}
        sizing="content"
        value={current}
      />
      <Hint>{text.settings.languageHint}</Hint>
      <SavingNote state={state} />
    </DetailSection>
  )
}

function ReviewSection() {
  const text = useProductText()
  const { locale } = useI18n()
  const { data: settings } = useSettings()
  const save = useSaveSettings()
  const [state, run] = useSaving()
  const value = settings?.review_time
  const choices = value && !REVIEW_TIMES.includes(value) ? [...REVIEW_TIMES, value].sort() : REVIEW_TIMES

  return (
    <DetailSection title={text.settings.review}>
      {value ? (
        <Select
          disabled={state === 'saving'}
          onValueChange={next => void run(() => save({ review_time: next }))}
          value={value}
        >
          <SelectTrigger aria-label={text.settings.review} className="w-28 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {choices.map(time => (
              <SelectItem key={time} value={time}>
                {time}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : null}
      <Hint>{fill(text.settings.reviewHint, { zone: zoneName(locale) })}</Hint>
      <SavingNote state={state} />
    </DetailSection>
  )
}

function MaterialsSection() {
  const text = useProductText()
  const now = useNow()
  const { data: files } = useMaterials()

  return (
    <DetailSection title={text.settings.materials}>
      {files && files.length === 0 ? <Quiet className="px-0">{text.settings.noMaterials}</Quiet> : null}
      <div className="-mx-2">
        {(files ?? []).map(file => (
          <PanelRow key={file.name} onClick={() => pushDetail({ kind: 'material', id: file.name })}>
            <FileText className="mt-0.5 size-4 shrink-0 text-(--ui-text-tertiary)" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-(--ui-text-primary)">{file.title}</span>
              <span className={`block truncate ${META_CLASS}`}>
                {fill(text.settings.updated, { time: when(text, file.updated_at, now) })}
              </span>
            </span>
            <ChevronRight className="mt-0.5 size-4 shrink-0 text-(--ui-text-quaternary)" />
          </PanelRow>
        ))}
      </div>
      <Hint>{text.settings.materialsHint}</Hint>
    </DetailSection>
  )
}

function AboutSection() {
  const text = useProductText()
  const { locale } = useI18n()

  return (
    <DetailSection title={text.settings.about}>
      <p className="text-[0.8125rem] font-medium text-(--ui-text-primary)">{text.settings.product}</p>
      <Hint>{text.settings.productHint}</Hint>
      <Hint>{fill(text.settings.timeZone, { zone: zoneName(locale) })}</Hint>
    </DetailSection>
  )
}

export function SettingsDetail({ canGoBack }: { canGoBack: boolean }) {
  const text = useProductText()

  return (
    <>
      <DetailHeader canGoBack={canGoBack}>{text.settings.open}</DetailHeader>
      <div className="min-h-0 flex-1 divide-y divide-(--ui-stroke-tertiary) overflow-y-auto" data-product-settings="">
        <LanguageSection />
        <ReviewSection />
        <MaterialsSection />
        <AboutSection />
      </div>
    </>
  )
}
