import { renderHook, type RenderHookResult } from '@testing-library/react'
import { createElement, type ReactNode } from 'react'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The product shell keeps the boss in Dora's one conversation. No app shortcut
// may open another session or window, a palette, settings, a panel or another
// profile there, and a plugin cannot run those actions by id either. The keys
// that act inside the conversation keep working.

const setMode = vi.hoisted(() => vi.fn())
const recordAction = vi.hoisted(() => vi.fn())
const openNewWindow = vi.hoisted(() => vi.fn())

vi.mock('@/themes/context', () => ({
  useTheme: () => ({ resolvedMode: 'dark' as const, setMode })
}))

vi.mock('@/store/desktop-metrics', async importOriginal => ({
  ...(await importOriginal<object>()),
  recordAction
}))

vi.mock('@/store/windows', async importOriginal => ({
  ...(await importOriginal<object>()),
  openNewWindow
}))

import { useKeybinds } from '@/app/hooks/use-keybinds'
import { comboFromEvent, IS_MAC } from '@/lib/keybinds/combo'
import { runPluginAppAction } from '@/lib/keybinds/plugin-actions'
import { $comboIndex } from '@/store/keybinds'
import { setProductShellForTest } from '@/store/windows'

const IN_CONVERSATION = new Set([
  'composer.focus',
  'conversation.scrollPageDown',
  'conversation.scrollPageUp',
  'view.findInPage',
  'view.findNext',
  'view.findPrevious'
])

const CODES: Record<string, string> = {
  '`': 'Backquote',
  '\\': 'Backslash',
  '[': 'BracketLeft',
  ']': 'BracketRight',
  ',': 'Comma',
  '=': 'Equal',
  '-': 'Minus',
  '.': 'Period',
  "'": 'Quote',
  ';': 'Semicolon',
  '/': 'Slash',
  space: 'Space',
  enter: 'Enter',
  escape: 'Escape',
  backspace: 'Backspace',
  delete: 'Delete',
  tab: 'Tab',
  pageup: 'PageUp',
  pagedown: 'PageDown',
  up: 'ArrowUp',
  down: 'ArrowDown',
  left: 'ArrowLeft',
  right: 'ArrowRight'
}

function codeFor(base: string): string {
  if (/^[a-z]$/.test(base)) {
    return `Key${base.toUpperCase()}`
  }

  if (/^[0-9]$/.test(base)) {
    return `Digit${base}`
  }

  return /^f\d{1,2}$/.test(base) ? base.toUpperCase() : (CODES[base] ?? base)
}

// The physical key only, so the combo resolves the way a real press does on any layout.
function keydown(combo: string): KeyboardEvent {
  const parts = combo.split('+')
  const base = parts.pop() ?? ''
  const held = new Set(parts)

  return new KeyboardEvent('keydown', {
    altKey: held.has('alt'),
    bubbles: true,
    cancelable: true,
    code: codeFor(base),
    ctrlKey: held.has('ctrl') || (held.has('mod') && !IS_MAC),
    key: 'Unidentified',
    metaKey: held.has('mod') && IS_MAC,
    shiftKey: held.has('shift')
  })
}

const deps = {
  archiveSelectedSession: vi.fn(),
  openNewSessionTab: vi.fn(),
  requestGateway: <T>() => Promise.resolve(undefined as T),
  startFreshSession: vi.fn(),
  toggleCommandCenter: vi.fn(),
  toggleSelectedPin: vi.fn()
}

const wrapper = ({ children }: { children: ReactNode }) =>
  createElement(MemoryRouter, { initialEntries: ['/dora-chat'] }, children)

let view: RenderHookResult<string, unknown>

beforeEach(() => {
  setProductShellForTest(true)
  view = renderHook(
    () => {
      useKeybinds(deps)

      return useLocation().pathname
    },
    { wrapper }
  )
})

afterEach(() => {
  view.unmount()
  setProductShellForTest(null)
  vi.clearAllMocks()
})

describe('shortcuts in the product shell', () => {
  it('does nothing for any shortcut that would lead out of the conversation', () => {
    const leaving = [...$comboIndex.get()].filter(([, ids]) => !ids.some(id => IN_CONVERSATION.has(id)))

    expect(leaving.length).toBeGreaterThan(30)

    for (const [combo] of leaving) {
      const event = keydown(combo)

      expect(comboFromEvent(event), combo).toBe(combo)
      window.dispatchEvent(event)
    }

    expect(recordAction).not.toHaveBeenCalled()
    expect(view.result.current).toBe('/dora-chat')
    expect(deps.startFreshSession).not.toHaveBeenCalled()
    expect(deps.openNewSessionTab).not.toHaveBeenCalled()
    expect(deps.toggleCommandCenter).not.toHaveBeenCalled()
    expect(deps.archiveSelectedSession).not.toHaveBeenCalled()
    expect(deps.toggleSelectedPin).not.toHaveBeenCalled()
    expect(openNewWindow).not.toHaveBeenCalled()
    expect(setMode).not.toHaveBeenCalled()
  })

  it('refuses a plugin that asks for those actions by id', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined)

    for (const id of ['nav.settings', 'nav.commandPalette', 'session.new', 'view.showBrowser', 'view.toggleSidebar']) {
      expect(runPluginAppAction('probe', id), id).toMatchObject({ ok: false })
    }

    expect(view.result.current).toBe('/dora-chat')
    expect(deps.startFreshSession).not.toHaveBeenCalled()
  })

  it('still runs the shortcuts that act inside the conversation', () => {
    expect(runPluginAppAction('probe', 'conversation.scrollPageDown')).toEqual({ ok: true })

    window.dispatchEvent(keydown('mod+f'))

    expect(recordAction).toHaveBeenCalledWith('view.findInPage', 'shortcut')
  })
})
