// The boss's language is a setting on the employee's side, because she speaks
// it to the boss too. This window follows that setting: the copy kept in the
// browser only decides the language of the first paint, before the employee
// has answered.

import { useEffect } from 'react'

import { useI18n } from '@/i18n'
import { isProductLocale, saveProductLocale } from '@/i18n/product-locale'

import { useSettings } from './api'

export function useLanguageFromSettings(): void {
  const { data } = useSettings()
  const { locale, setLocale } = useI18n()
  const wanted = data?.language

  useEffect(() => {
    if (!isProductLocale(wanted) || wanted === locale) {
      return
    }

    saveProductLocale(wanted)
    void setLocale(wanted)
    // Only the stored setting moves the window; a switch made here saves it there first.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted])
}
