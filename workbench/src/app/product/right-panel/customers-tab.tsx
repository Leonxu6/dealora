import { useMemo, useState } from 'react'

import { SearchField } from '@/components/ui/search-field'
import { TextTab, TextTabMeta } from '@/components/ui/text-tab'
import { cn } from '@/lib/utils'

import { type Company, PRODUCT_STAGES, useCustomers } from '../api'
import { openDetail } from '../detail/store'
import { label, useProductText } from '../messages'
import { META_CLASS, PanelRow, Quiet } from '../parts'

export function CustomerRow({ company, onOpen }: { company: Company; onOpen: () => void }) {
  const text = useProductText()

  return (
    <PanelRow onClick={onOpen}>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-(--ui-text-primary)">{company.name}</span>
        <span className={cn('block truncate', META_CLASS)}>
          {[label(text.stage, company.stage), company.industry ?? ''].filter(Boolean).join(' · ')}
        </span>
      </span>
    </PanelRow>
  )
}

/** Every company she has found, by where it stands. */
export function CustomersTab() {
  const text = useProductText()
  const { data } = useCustomers()
  const [stage, setStage] = useState<'all' | string>('all')
  const [query, setQuery] = useState('')

  const companies = useMemo(() => {
    const needle = query.trim().toLowerCase()

    return (data?.companies ?? []).filter(
      company =>
        (stage === 'all' || company.stage === stage) &&
        (!needle ||
          [company.name, company.industry, company.website, company.need].some(value =>
            (value ?? '').toLowerCase().includes(needle)
          ))
    )
  }, [data, query, stage])

  if (!data) {
    return null
  }

  const total = data.companies.length
  // Only the stages that hold someone: an empty stage is not a choice worth offering.
  const stages = PRODUCT_STAGES.filter(code => (data.counts[code] ?? 0) > 0)

  if (total === 0) {
    return <Quiet className="px-3.5 pt-3">{text.customers.empty}</Quiet>
  }

  return (
    <div className="px-1.5 pb-4">
      <div className="px-2 pt-2">
        <SearchField
          aria-label={text.customers.search}
          containerClassName="w-full"
          onChange={setQuery}
          placeholder={text.customers.search}
          value={query}
        />
      </div>
      <div className="flex flex-wrap gap-x-2 px-1 pb-1 pt-1">
        <TextTab active={stage === 'all'} onClick={() => setStage('all')}>
          {text.customers.all}
          <TextTabMeta>{total}</TextTabMeta>
        </TextTab>
        {stages.map(code => (
          <TextTab active={stage === code} key={code} onClick={() => setStage(code)}>
            {label(text.stage, code)}
            <TextTabMeta>{data.counts[code]}</TextTabMeta>
          </TextTab>
        ))}
      </div>
      {companies.length === 0 ? (
        <Quiet>{text.customers.emptyFilter}</Quiet>
      ) : (
        companies.map(company => (
          <CustomerRow
            company={company}
            key={company.id}
            onOpen={() => openDetail({ kind: 'customer', id: company.id })}
          />
        ))
      )}
    </div>
  )
}
