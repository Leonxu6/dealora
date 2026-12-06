// @vitest-environment jsdom
// Settings: the language is saved on the employee's side first (she speaks it
// to the boss too), then the window switches; a failed save leaves both as
// they were. The materials open read-only. The window follows the stored
// language when it differs from the one it painted first.
import { act, cleanup, fireEvent, render, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type * as I18n from '@/i18n'

import type { Material, ProductSettings } from '../api'
import { useLanguageFromSettings } from '../language-sync'
import { zhHant as text } from '../messages/zh-hant'

import { SettingsDetail } from './settings-detail'
import { $detailStack } from './store'

const order: string[] = []

const state: { locale: string; settings: ProductSettings; failSave: boolean } = {
  locale: 'zh-hant',
  settings: { language: 'zh-hant', languages: ['zh-hant', 'zh', 'en'], review_time: '18:00', timezone: 'Asia/Hong_Kong' },
  failSave: false
}

const save = vi.fn(async (patch: Partial<ProductSettings>) => {
  order.push(`save:${JSON.stringify(patch)}`)

  if (state.failSave) {
    throw new Error('offline')
  }

  return { ...state.settings, ...patch }
})

const setLocale = vi.fn(async (next: string) => {
  order.push(`locale:${next}`)
})

const material: Material = {
  name: 'product.md',
  title: 'Dealora 產品資料',
  text: '# Dealora 產品資料\n內容',
  updated_at: '2026-12-03T02:33:00+08:00'
}

vi.mock('../api', () => ({
  useMaterials: () => ({ data: [material] }),
  useSaveSettings: () => save,
  useSettings: () => ({ data: state.settings })
}))

vi.mock('@/i18n', async original => ({
  ...(await original<typeof I18n>()),
  useI18n: () => ({ locale: state.locale, setLocale })
}))

afterEach(() => {
  cleanup()
  order.length = 0
  save.mockClear()
  setLocale.mockClear()
  state.locale = 'zh-hant'
  state.settings = { language: 'zh-hant', languages: ['zh-hant', 'zh', 'en'], review_time: '18:00', timezone: 'Asia/Hong_Kong' }
  state.failSave = false
  window.localStorage.clear()
  $detailStack.set([])
})

describe('the language setting', () => {
  it('saves the choice on her side, then switches this window and remembers it here', async () => {
    const { getByText } = render(<SettingsDetail canGoBack={false} />)

    await act(async () => {
      fireEvent.click(getByText('English'))
    })

    expect(order).toEqual(['save:{"language":"en"}', 'locale:en'])
    expect(window.localStorage.getItem('dealora.locale')).toBe('en')
  })

  it('keeps the language when the save fails, and says so', async () => {
    state.failSave = true
    const { getByRole, getByText } = render(<SettingsDetail canGoBack={false} />)

    await act(async () => {
      fireEvent.click(getByText('简体中文'))
    })

    expect(setLocale).not.toHaveBeenCalled()
    expect(window.localStorage.getItem('dealora.locale')).toBeNull()
    expect(getByRole('status').textContent).toBe(text.settings.failed)
  })

  it('follows the stored language when this window painted another one first', () => {
    state.settings = { ...state.settings, language: 'zh' }
    renderHook(() => useLanguageFromSettings())

    expect(setLocale).toHaveBeenCalledWith('zh')
    expect(window.localStorage.getItem('dealora.locale')).toBe('zh')
  })

  it('leaves the window alone when it already speaks the stored language', () => {
    renderHook(() => useLanguageFromSettings())

    expect(setLocale).not.toHaveBeenCalled()
  })
})

describe('the materials', () => {
  it('lists what she works from and opens it on top of the settings', () => {
    $detailStack.set([{ kind: 'settings', id: 'settings' }])
    const { getByText } = render(<SettingsDetail canGoBack={false} />)

    fireEvent.click(getByText(material.title))

    expect($detailStack.get()).toEqual([
      { kind: 'settings', id: 'settings' },
      { kind: 'material', id: 'product.md' }
    ])
  })
})
