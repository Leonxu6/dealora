// The product shell's own wording. Kept apart from the app catalog in
// `src/i18n`: these strings exist only in the Dealora product shell, in the
// three languages the product offers, and follow the boss's language choice
// (the same locale the surrounding app uses in this shell).

import { useI18n } from '@/i18n'

import { en } from './en'
import { zh } from './zh'
import { type ProductText, zhHant } from './zh-hant'

export type { ProductText }

const CATALOG: Record<string, ProductText> = { 'zh-hant': zhHant, zh, en }

export function productText(locale: string): ProductText {
  return CATALOG[locale] ?? zhHant
}

export function useProductText(): ProductText {
  return productText(useI18n().locale)
}

/**
 * Fill `{name}` placeholders. When a value is missing the sentence is tidied
 * so it still reads: the empty quotes and the dangling colon that the missing
 * value leaves behind are removed.
 */
export function fill(template: string, values: Record<string, null | number | string | undefined>): string {
  let missing = false

  const filled = template.replace(/\{(\w+)\}/g, (_, key: string) => {
    const value = values[key]

    if (value === null || value === undefined || value === '') {
      missing = true

      return ''
    }

    return String(value)
  })

  if (!missing) {
    return filled
  }

  return filled
    .replace(/[「"]\s*[」"]/g, '')
    .replace(/[：:]\s*$/, '')
    .trim()
}

/** A code looked up in one group of the catalog; unknown codes show as written. */
export function label(group: Record<string, string>, code: null | string | undefined): string {
  if (!code) {
    return ''
  }

  return group[code] ?? code
}
