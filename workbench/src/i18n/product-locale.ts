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

/** The language of the first paint: the one saved in this browser, else the browser's own. */
export function productLocale(): ProductLocale {
  let saved: null | string = null

  try {
    saved = window.localStorage.getItem(PRODUCT_LOCALE_STORAGE_KEY)
  } catch {
    // Storage disabled: go by the browser.
  }

  return isProductLocale(saved) ? saved : browserLocale()
}

/**
 * The product language closest to a browser's: Chinese for a Chinese browser (Traditional for
 * Taiwan, Hong Kong and Macau), English for any other. A boss on a new browser then does not see
 * a language they do not read while the employee's setting is on its way.
 */
export function browserLocale(languages: readonly string[] = browserLanguages()): ProductLocale {
  for (const tag of languages) {
    const lower = tag.toLowerCase()

    if (/^zh-(hant|tw|hk|mo)(-|$)/.test(lower)) {
      return 'zh-hant'
    }

    if (lower === 'zh' || lower.startsWith('zh-')) {
      return 'zh'
    }

    if (lower === 'en' || lower.startsWith('en-')) {
      return 'en'
    }
  }

  return languages.length > 0 ? 'en' : DEFAULT_PRODUCT_LOCALE
}

function browserLanguages(): readonly string[] {
  try {
    return navigator.languages?.length ? navigator.languages : [navigator.language].filter(Boolean)
  } catch {
    return []
  }
}

export function saveProductLocale(locale: ProductLocale) {
  try {
    window.localStorage.setItem(PRODUCT_LOCALE_STORAGE_KEY, locale)
  } catch {
    // Private mode / storage disabled: the choice lasts for this load only.
  }
}
