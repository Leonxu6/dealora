import { afterEach, describe, expect, it } from 'vitest'

import { browserLocale, DEFAULT_PRODUCT_LOCALE, productLocale, saveProductLocale } from './product-locale'

describe('productLocale', () => {
  afterEach(() => window.localStorage.clear())

  it('follows the browser when nothing is saved', () => {
    expect(productLocale()).toBe(browserLocale())
  })

  it('returns a saved choice', () => {
    saveProductLocale('en')

    expect(productLocale()).toBe('en')
  })

  it('ignores a stored value the product does not offer', () => {
    window.localStorage.setItem('dealora.locale', 'ja')

    expect(productLocale()).toBe(browserLocale())
  })
})

describe('browserLocale', () => {
  it('reads Chinese browsers by script and region', () => {
    expect(browserLocale(['zh-HK', 'en'])).toBe('zh-hant')
    expect(browserLocale(['zh-Hant-TW'])).toBe('zh-hant')
    expect(browserLocale(['zh-CN'])).toBe('zh')
    expect(browserLocale(['zh'])).toBe('zh')
  })

  it('gives every other browser English', () => {
    expect(browserLocale(['en-US'])).toBe('en')
    expect(browserLocale(['fr-FR', 'zh-TW'])).toBe('zh-hant')        // the first language the product offers wins
    expect(browserLocale(['fr-FR', 'de'])).toBe('en')
  })

  it('keeps the product default when the browser says nothing', () => {
    expect(browserLocale([])).toBe(DEFAULT_PRODUCT_LOCALE)
    expect(DEFAULT_PRODUCT_LOCALE).toBe('zh-hant')
  })
})
