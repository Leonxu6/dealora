// @vitest-environment jsdom
// The boss cannot end up on a stock page: whatever sends the window there, the
// conversation comes back. A request for a new conversation reopens hers.
import { act, renderHook } from '@testing-library/react'
import { createElement, type ReactNode } from 'react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { describe, expect, it, vi } from 'vitest'

import { requestFreshSession } from '@/store/profile'

import { useStayInConversation } from './stay-in-conversation'

const openEmployeeChat = vi.hoisted(() => vi.fn(async () => undefined))

vi.mock('@/plugins/dealora/employee-chat', () => ({ openEmployeeChat }))

const wrapper = ({ children }: { children: ReactNode }) =>
  createElement(MemoryRouter, { initialEntries: ['/her-chat'] }, children)

function mount() {
  return renderHook(
    () => {
      useStayInConversation()

      return { navigate: useNavigate(), pathname: useLocation().pathname }
    },
    { wrapper }
  )
}

describe('staying in the conversation', () => {
  it('puts the conversation back when the window is sent to a stock page', () => {
    const { result, unmount } = mount()

    for (const page of ['/settings', '/command-center', '/agents', '/cron', '/capabilities']) {
      act(() => void result.current.navigate(page))

      expect(result.current.pathname, page).toBe('/her-chat')
    }

    unmount()
  })

  it('reopens her conversation when a new one is asked for', () => {
    const { unmount } = mount()

    act(() => requestFreshSession())

    expect(openEmployeeChat).toHaveBeenCalledTimes(1)
    unmount()
  })
})
