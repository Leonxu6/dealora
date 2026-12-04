import { afterEach, describe, expect, it } from 'vitest'

import { DEFAULT_PRODUCT_LOCALE, productLocale, saveProductLocale } from './product-locale'

describe('productLocale', () => {
  afterEach(() => window.localStorage.clear())

  it('defaults to Traditional Chinese', () => {
    expect(productLocale()).toBe(DEFAULT_PRODUCT_LOCALE)
    expect(DEFAULT_PRODUCT_LOCALE).toBe('zh-hant')
  })

  it('returns a saved choice', () => {
    saveProductLocale('en')

    expect(productLocale()).toBe('en')
  })

  it('ignores a stored value the product does not offer', () => {
    window.localStorage.setItem('dealora.locale', 'ja')

    expect(productLocale()).toBe(DEFAULT_PRODUCT_LOCALE)
  })
})
