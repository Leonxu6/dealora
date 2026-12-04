// The boss has one place: the conversation with the employee. Whatever still
// asks the window for a stock page (a typed address, Back, a button in a
// notice) gets the conversation put back, and a request for a new
// conversation (the reload-failure screen, a notice's button) reopens hers.

import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { appViewForPath, NEW_CHAT_ROUTE } from '@/app/routes'
import { openEmployeeChat } from '@/plugins/dealora/employee-chat'
import { $freshSessionRequest } from '@/store/profile'

// One window, one conversation: the last chat path it showed.
let lastChatPath = NEW_CHAT_ROUTE

export function useStayInConversation(): void {
  const { pathname } = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    if (appViewForPath(pathname) === 'chat') {
      lastChatPath = pathname
    } else {
      navigate(lastChatPath, { replace: true })
    }
  }, [navigate, pathname])

  useEffect(() => $freshSessionRequest.listen(() => void openEmployeeChat()), [])
}
