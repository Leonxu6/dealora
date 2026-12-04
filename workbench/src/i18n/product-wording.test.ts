// The product shell's wording replaces real stock lines (a renamed key upstream
// would silently stop replacing anything), says each one in all three product
// languages, never names Hermes, and leaves the stock catalog itself alone.
import { afterAll, describe, expect, it } from 'vitest'

import { TRANSLATIONS } from './catalog'
import { PRODUCT_LOCALES } from './product-locale'
import { PRODUCT_WORDING, registerProductWording } from './product-wording'
import { resetAppLocaleRegistry, resolveTranslations } from './registry'

function at(tree: unknown, path: string): unknown {
  return path.split('.').reduce<unknown>((node, key) => (node as Record<string, unknown> | undefined)?.[key], tree)
}

afterAll(() => resetAppLocaleRegistry())

describe('the product wording', () => {
  const keys = Object.keys(PRODUCT_WORDING['zh-hant'])

  it('replaces lines the stock catalog really has, as plain strings', () => {
    for (const key of keys) {
      expect(typeof at(TRANSLATIONS.en, key), key).toBe('string')
    }
  })

  it('says every line in each product language, none of them naming Hermes', () => {
    for (const locale of PRODUCT_LOCALES) {
      expect(Object.keys(PRODUCT_WORDING[locale]).sort(), locale).toEqual([...keys].sort())

      for (const text of Object.values(PRODUCT_WORDING[locale])) {
        expect(text).not.toMatch(/hermes/i)
      }
    }
  })

  it('is what the product languages resolve to once registered', () => {
    registerProductWording()

    for (const locale of PRODUCT_LOCALES) {
      const resolved = resolveTranslations(locale)

      for (const key of keys) {
        expect(at(resolved, key), `${locale} ${key}`).toBe(PRODUCT_WORDING[locale][key])
      }
    }

    expect(at(TRANSLATIONS['zh-hant'], 'assistant.thread.loadingResponse')).toMatch(/Hermes/)
  })
})
