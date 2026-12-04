import { afterEach, describe, expect, it } from 'vitest'

import { browserTabTitle } from './browser-tab-title'
import { isMainWindow, isProductShell, setProductShellForTest } from './windows'

describe('product shell flag', () => {
  afterEach(() => setProductShellForTest(null))

  it('is off under test unless a test opts in, so stock-shell tests are unaffected', () => {
    expect(isProductShell()).toBe(false)
  })

  it('is not the Hermes main window: no first-run intro or onboarding', () => {
    expect(isMainWindow()).toBe(true)

    setProductShellForTest(true)

    expect(isProductShell()).toBe(true)
    expect(isMainWindow()).toBe(false)
  })

  it('titles the browser tab with the product name only', () => {
    const status = { caption: 'Bot Chat — dora', needsInput: false, unread: 2, working: true }

    expect(browserTabTitle(status)).toBe('(2) ● Bot Chat — dora · Hermes')

    setProductShellForTest(true)

    expect(browserTabTitle(status)).toBe('Dealora')
  })
})
