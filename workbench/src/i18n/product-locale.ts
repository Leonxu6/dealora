// The Dealora product shell's interface language. It is the boss's own choice
// (Settings › Language), stored per browser — independent of the launch
// profile's `display.language`, which the product shell neither reads nor
// writes.

const PRODUCT_LOCALE_STORAGE_KEY = 'dealora.locale'

export const PRODUCT_LOCALES = ['zh-hant', 'zh', 'en'] as const

export type ProductLocale = (typeof PRODUCT_LOCALES)[number]

export const DEFAULT_PRODUCT_LOCALE: ProductLocale = 'zh-hant'

export const isProductLocale = (value: unknown): value is ProductLocale =>
  typeof value === 'string' && (PRODUCT_LOCALES as readonly string[]).includes(value)

export function productLocale(): ProductLocale {
  try {
    const saved = window.localStorage.getItem(PRODUCT_LOCALE_STORAGE_KEY)

    return isProductLocale(saved) ? saved : DEFAULT_PRODUCT_LOCALE
  } catch {
    return DEFAULT_PRODUCT_LOCALE
  }
}

export function saveProductLocale(locale: ProductLocale) {
  try {
    window.localStorage.setItem(PRODUCT_LOCALE_STORAGE_KEY, locale)
  } catch {
    // Private mode / storage disabled: the choice lasts for this load only.
  }
}
